"""AppContext - jedyna rzecz, jaką apka dostaje od huba.

To jest granica systemu. Wszystko, co apka może zrobić, przechodzi przez ten
obiekt. Apka nie importuje bazy, nie zna FastAPI, nie wie o innych apkach.
Dlatego można ją napisać i przetestować w notebooku.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy.orm import Session

from core.artifacts import ArtifactStore
from core.config import FILES_DIR, get_settings
from core.models import Job, User
from core.providers import (ASRProvider, ImageProvider, LLMProvider,
                            SearchProvider, get_asr, get_images, get_llm,
                            get_search)


class _WithModel:
    """Provider z podmienionym modelem na czas jednego zadania.

    Instancje providerów są buforowane i współdzielone między równoległymi
    zadaniami. Ustawienie `llm.model` wprost sprawiłoby, że wybór jednego
    użytkownika wyciekłby na cudze zadanie.
    """

    def __init__(self, inner, model: str):
        self._inner = inner
        self.model = model
        self.name = getattr(inner, "name", "?")

    def __getattr__(self, item):
        return getattr(self._inner, item)

    def complete(self, prompt, *, system=None, **kw):
        return self._inner.complete(prompt, system=system, **{"model": self.model, **kw})

    def chat(self, messages, **kw):
        return self._inner.chat(messages, **{"model": self.model, **kw})

    def stream(self, prompt, *, system=None, **kw):
        return self._inner.stream(prompt, system=system, **{"model": self.model, **kw})

    def structured(self, prompt, *, schema, system=None, **kw):
        return self._inner.structured(prompt, schema=schema, system=system,
                                      **{"model": self.model, **kw})

    def transcribe(self, path, **kw):
        return self._inner.transcribe(path, **{"model": self.model, **kw})

    def generate(self, prompt, **kw):
        return self._inner.generate(prompt, **{"model": self.model, **kw})


@dataclass
class AppContext:
    user: User
    db: Session
    llm: LLMProvider
    asr: ASRProvider
    images: ImageProvider
    # Wyszukiwarka nie ma katalogu modeli, więc nie przechodzi przez _WithModel -
    # nie ma czego podmieniać na czas jednego zadania.
    search: SearchProvider
    artifacts: ArtifactStore
    workdir: Path
    profile: str
    job: Job | None = None
    # Model wybrany na ten przebieg. None = domyślny providera.
    model: str | None = None
    _buffer: list[str] = field(default_factory=list)
    _last_flush: float = 0.0

    # Jak często najwyżej zapisujemy częściowy wynik do bazy. Strumień z modelu
    # potrafi dać kilkaset kawałków na odpowiedź; zapis każdego z nich to kilkaset
    # commitów rywalizujących o blokadę z odpytywaniem statusu. Co pół sekundy
    # user i tak nie zauważy różnicy.
    FLUSH_INTERVAL_S = 0.5

    @classmethod
    def build(cls, db: Session, user: User, job: Job | None = None,
              model: str | None = None, uses: str = "llm") -> "AppContext":
        settings = get_settings()
        llm, asr, images = get_llm(), get_asr(), get_images()
        search = get_search()

        # Wybrany model dotyczy tego providera, którego apka używa. Transkryptor
        # dostaje rozmiar Whispera, apka LLM-owa - model językowy; podmiana
        # nie tego providera co trzeba byłaby cicha i myląca.
        if model and settings.model_allowed(model, settings.provider_for(uses)):
            # provider jest współdzielony między zadaniami, więc nie wolno
            # nadpisać mu pola - owijamy go na czas tego jednego przebiegu
            wrapped = _WithModel({"llm": llm, "asr": asr, "images": images}[uses], model)
            llm, asr, images = (
                (wrapped, asr, images) if uses == "llm"
                else (llm, wrapped, images) if uses == "asr"
                else (llm, asr, wrapped)
            )

        return cls(
            user=user,
            db=db,
            llm=llm,
            asr=asr,
            images=images,
            search=search,
            artifacts=ArtifactStore(db, user),
            workdir=FILES_DIR,
            profile=settings.profile,
            job=job,
            model=model,
        )

    # --- raportowanie postępu (odpowiednik gr.Progress) --------------------

    def progress(self, fraction: float, step: str = "") -> None:
        """Powiedz użytkownikowi, na czym stoisz.

            ctx.progress(0.4, "transkrybuję fragment 3 z 8")

        W notebooku po prostu drukuje. W hubie ląduje w pasku postępu.
        """
        pct = max(0, min(100, int(fraction * 100)))
        if self.job is None:
            print(f"[{pct:3d}%] {step}")
            return
        self.job.progress = pct
        self.job.step = step[:120]
        self.db.commit()

    def emit(self, text: str) -> None:
        """Dorzuć kawałek wyniku, zanim całość będzie gotowa.

            for token in ctx.llm.stream(prompt):
                ctx.emit(token)

        Użytkownik widzi tekst pojawiający się na bieżąco - to, co w Gradio
        dawało `yield`. Nie zastępuje zwracanego wyniku, tylko go zapowiada.
        """
        self._buffer.append(text)
        if self.job is None:
            print(text, end="", flush=True)
            return

        now = time.monotonic()
        if now - self._last_flush < self.FLUSH_INTERVAL_S:
            return
        self._flush(now)

    def flush(self) -> None:
        """Wymuś zapis tego, co zebrane. Hub woła to po zakończeniu apki,
        żeby ostatni fragment nie przepadł przez throttling."""
        if self.job is not None and self._buffer:
            self._flush(time.monotonic())

    def _flush(self, now: float) -> None:
        self._last_flush = now
        self.job.partial = "".join(self._buffer)[-8000:]
        self.db.commit()


def notebook_context(email: str = "dev@local") -> AppContext:
    """Do użycia w Jupyterze:

        from core.context import notebook_context
        from apps.copywriter.app import run

        ctx = notebook_context()
        run(ctx, {"source_text": "...", "format": "post"})

    Ten sam kod, który potem działa na produkcji. Zero przepisywania.
    ctx.progress() i ctx.emit() drukują wtedy do konsoli zamiast do bazy.
    """
    from core.auth import get_or_create_user
    from core.db import SessionLocal, init_db

    init_db()
    db = SessionLocal()
    user = get_or_create_user(db, email)
    return AppContext.build(db, user)
