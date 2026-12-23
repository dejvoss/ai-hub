"""Wykonywanie zadań: kolejka, limit czasu, postęp, odzyskiwanie po restarcie.

To jest ta część, którą Gradio robiło za Ciebie automatycznie. Cztery rzeczy:

  1. KOLEJKA - ograniczona liczba zadań naraz. Bez tego pięć osób klikających
     naraz uruchamia pięć Whisperów i sprzęt klęka.
  2. LIMIT CZASU - Ollama potrafi się zawiesić. Bez terminu zadanie wisi
     w stanie "przetwarzam" w nieskończoność, a próba przepada.
  3. POSTĘP - odpowiednik gr.Progress: apka mówi "3 z 8", user to widzi.
  4. ODZYSKIWANIE - po restarcie huba zadania w locie giną razem z procesem.
     Bez sprzątania zostają na zawsze "w trakcie".
"""
from __future__ import annotations

import logging
import os
import socket
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

from core.context import AppContext
from core.db import session_scope
from core.models import Job, User
from core.quota import refund
from core.registry import get_app

log = logging.getLogger(__name__)

# Ile zadań może iść naraz. Na jednym komputerze z Whisperem 1-2 to rozsądek.
# Cztery, nie dwa. Transkrypcje i tak nie policzą się równolegle - dzielą
# JEDEN `WhisperModel` (provider jest cache'owany), a ctranslate2 szereguje
# wywołania u siebie, gdy `num_workers=1`. Wątków dokładamy po to, żeby lekkie
# zadanie (copywriter, SEO, profil firmy) mogło minąć transkrypcję trwającą
# kwadrans, zamiast czekać za nią w kolejce. Podnosisz wyżej - pamiętaj, że
# każde zadanie to osobne połączenie do bazy i osobny bufor postępu.
MAX_WORKERS = int(os.getenv("HUB_WORKERS", "4"))
# Domyślny limit czasu; apka może go nadpisać w MANIFEST["timeout"].
DEFAULT_TIMEOUT = int(os.getenv("HUB_JOB_TIMEOUT", "900"))

_executor = ThreadPoolExecutor(max_workers=MAX_WORKERS, thread_name_prefix="hub-job")

# Znak życia zadania. Proces stempluje swoje zadania co HEARTBEAT_S; zadanie
# bez stempla od STALE_AFTER_S uznajemy za osierocone i zwracamy próbę.
HEARTBEAT_S = 15
STALE_AFTER_S = 60
# Co ile sprawdzać, czy któreś zadanie przekroczyło swój limit czasu. Rzadziej
# niż znak życia, bo to zapytanie po całej tabeli, a spóźnienie o minutę przy
# limicie liczonym w kwadransach nikomu nie szkodzi.
WATCHDOG_S = 60

# Kto jestem. Host w nazwie ma znaczenie, gdy hub stoi w kilku kontenerach.
OWNER = f"{socket.gethostname()}:{os.getpid()}:{uuid.uuid4().hex[:6]}"

_mine: set[str] = set()          # zadania tego procesu (w kolejce i w biegu)
_mine_lock = threading.Lock()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def submit(job_id: str, user_id: str, slug: str, inputs: dict,
           parent_id: str | None, model: str | None = None) -> None:
    """Wrzuca zadanie do kolejki. Wraca natychmiast - użytkownik nie czeka."""
    with _mine_lock:
        _mine.add(job_id)
    _mark_alive([job_id])        # zadanie czekające w kolejce też żyje
    _executor.submit(_run, job_id, user_id, slug, inputs, parent_id, model)


def _mark_alive(job_ids: list[str]) -> None:
    if not job_ids:
        return
    with session_scope() as db:
        db.query(Job).filter(Job.id.in_(job_ids)).update(
            {Job.owner: OWNER, Job.heartbeat_at: _now()}, synchronize_session=False
        )


def _petla_utrzymania() -> None:
    """Jeden wątek na proces: stempluje swoje zadania i zamyka przeterminowane.

    Znak życia jest tańszy i pewniejszy niż stemplowanie z wnętrza apki: długa
    transkrypcja potrafi nie zgłosić postępu przez kilka minut, a mimo to żyje.

    Watchdog dołączył tu, bo przez długi czas był NAPISANY, ale nikt go nie
    wołał - `main.py` uruchamiał przy starcie tylko `recover_stale_jobs()`.
    Zadanie z zawieszonym wątkiem zostawało wtedy w stanie `running` na zawsze
    i zabierało jednego z workerów; nikt tego nie zauważył, bo wątki kończyły
    się same. Osobnego wątku nie zakładamy - ten już tyka.
    """
    od_watchdoga = 0
    while True:
        time.sleep(HEARTBEAT_S)
        with _mine_lock:
            ids = list(_mine)
        try:
            _mark_alive(ids)
        except Exception:
            log.exception("Nie udało się odświeżyć znaku życia zadań")

        od_watchdoga += HEARTBEAT_S
        if od_watchdoga < WATCHDOG_S:
            continue
        od_watchdoga = 0
        try:
            zamkniete = timeout_watchdog()
            if zamkniete:
                log.warning("Watchdog zamknął %s przeterminowanych zadań", zamkniete)
        except Exception:
            log.exception("Watchdog zadań nie zadziałał")


threading.Thread(target=_petla_utrzymania, daemon=True, name="hub-utrzymanie").start()


def queue_depth() -> int:
    """Ile zadań czeka. Pokazujemy to userowi, żeby wiedział, że nic nie zawisło."""
    return _executor._work_queue.qsize()  # noqa: SLF001


def _run(job_id: str, user_id: str, slug: str, inputs: dict,
         parent_id: str | None, model: str | None = None) -> None:
    spec = get_app(slug)
    with session_scope() as db:
        job = db.get(Job, job_id)
        user = db.get(User, user_id)
        if job is None or user is None or spec is None:
            return

        timeout = int(getattr(spec, "timeout", 0) or DEFAULT_TIMEOUT)
        job.status = "running"
        job.started_at = _now()
        job.step = "start"
        db.commit()

        ctx = AppContext.build(db, user, job=job, model=model, uses=spec.uses)
        try:
            result = spec.run(ctx, inputs)  # type: ignore[misc]
            ctx.flush()  # ostatni fragment strumienia, pominięty przez throttling

            art = ctx.artifacts.save(
                app_slug=slug,
                type=result.get("type", spec.produces or "text"),
                title=result.get("title", spec.name),
                content=result.get("content"),
                path=result.get("path"),
                meta={**result.get("meta", {}), "czas_s": _elapsed(job),
                      **({"model": model} if model else {})},
                parent_id=parent_id,
            )
            job.artifact_id = art.id
            job.status = "done"
            job.progress = 100
            job.step = ""
        except Exception as e:
            log.exception("Zadanie %s (%s) nie powiodło się", job_id, slug)
            # Watchdog mógł już zamknąć to zadanie i ODDAĆ próbę. Drugi zwrot
            # byłby darmowym uruchomieniem, a nasz komunikat zastąpiłby
            # prawdziwy powód ("przekroczono limit czasu").
            db.refresh(job)
            if job.status == "error" and job.finished_at is not None:
                log.info("Zadanie %s zamknął wcześniej watchdog - nie dubluję zwrotu", job_id)
            else:
                job.status = "error"
                job.error = _friendly_error(e)
                refund(db, user, slug, spec.cost)  # błąd systemu nie zjada próby
        finally:
            job.finished_at = _now()
            db.commit()
            with _mine_lock:
                _mine.discard(job_id)

        # informacyjnie: zadanie przekroczyło rozsądny czas, choć się udało
        if job.status == "done" and _elapsed(job) > timeout:
            log.warning("Zadanie %s trwało %ss (limit %ss)", job_id, _elapsed(job), timeout)


def _elapsed(job: Job) -> int:
    start = job.started_at or job.created_at
    if start is None:
        return 0
    if start.tzinfo is None:
        start = start.replace(tzinfo=timezone.utc)
    return int((_now() - start).total_seconds())


def _adres_z_wyjatku(e: Exception) -> str:
    """Host i port z nieudanego żądania. httpx wiesza je przy wyjątku, więc
    nie trzeba zgadywać, do czego hub akurat nie mógł się dobić."""
    url = getattr(getattr(e, "request", None), "url", None)
    if url is None:
        return ""
    host = getattr(url, "host", "") or ""
    port = getattr(url, "port", None)
    return f"{host}:{port}" if host and port else host


def _friendly_error(e: Exception) -> str:
    """Surowe wyjątki z httpx nic userowi nie mówią. Tłumaczymy trzy najczęstsze."""
    name = type(e).__name__
    text = str(e)

    if "ConnectError" in name or "ConnectTimeout" in name:
        gdzie = _adres_z_wyjatku(e)
        if gdzie.endswith(":11434"):
            return (
                f"Nie udało się połączyć z Ollamą pod adresem {gdzie}. "
                "Sprawdź, czy działa (`ollama list`). Jeśli hub stoi w kontenerze, "
                "Ollama musi słuchać na 0.0.0.0, a nie tylko na 127.0.0.1 - "
                "inaczej jest dla kontenera niewidoczna."
            )
        if gdzie:
            # Na profilu `local` po sieci chodzi nie tylko Ollama: wyszukiwarka
            # i generator obrazów też. Zdanie "sprawdź, czy Ollama działa"
            # wysyłało wtedy w maliny - stąd nazwa hosta wprost z żądania.
            return (
                f"Nie udało się połączyć z {gdzie}. Sprawdź, czy ta usługa działa "
                "i czy jest osiągalna stamtąd, gdzie stoi hub."
            )
        return (
            "Nie udało się połączyć z modelem. Sprawdź, czy Ollama działa "
            "na Twoim komputerze (`ollama serve`, potem `ollama list`)."
        )
    if "Timeout" in name:
        return "Model nie odpowiedział w wyznaczonym czasie. Spróbuj ponownie lub użyj krótszego materiału."
    if "401" in text or "invalid_api_key" in text:
        # Bez nazwy konkretnej zmiennej: to samo zdanie dostaje apka licząca
        # przez LLM, przez ASR i przez obrazy, a każda z nich może czytać inny
        # klucz. Podpowiadamy więc, GDZIE sprawdzić, który to.
        return (
            "Klucz API został odrzucony przez providera. Sprawdź go w pliku .env - "
            "którą zmienną czyta hub, mówi 'api_key_env' w config.yaml."
        )
    if "429" in text or "insufficient_quota" in text:
        return "Provider odrzucił żądanie z powodu limitu po swojej stronie."

    # ValueError i RuntimeError to wyjątki, które apka rzuca CELOWO - ich treść
    # jest już zdaniem po polsku ("Podaj transkrypt."). Doklejanie do niej nazwy
    # klasy zamienia gotowy komunikat w coś, co wygląda na awarię. Przy innych
    # typach nazwa zostaje: tam jest to jedyna wskazówka, co właściwie padło.
    if type(e) in (ValueError, RuntimeError):
        return text[:500]
    return f"{name}: {text}"[:500]


def recover_stale_jobs() -> int:
    """Sprzątanie po restarcie - wołane przy starcie huba.

    Zadanie w stanie pending/running po restarcie jest martwe: wątek, który je
    wykonywał, zginął razem z procesem. Zostawione tak, wisiałoby wiecznie
    w interfejsie jako "przetwarzam", a użytkownik straciłby próbę bezpowrotnie.
    """
    now = _now()
    dead_before = now - timedelta(seconds=STALE_AFTER_S)
    never_started_before = now - timedelta(seconds=5)
    recovered = 0
    with session_scope() as db:
        candidates = (
            db.query(Job).filter(Job.status.in_(["pending", "running"])).all()
        )
        with _mine_lock:
            mine = set(_mine)      # migawka, żeby nie czytać zbioru w trakcie zmian
        stale = [
            j for j in candidates
            if _looks_orphaned(j, mine, dead_before, never_started_before)
        ]
        for job in stale:
            job.status = "error"
            job.error = "Zadanie przerwane przez restart usługi. Próba została zwrócona."
            job.finished_at = _now()
            user = db.get(User, job.user_id)
            spec = get_app(job.app_slug)
            if user and spec:
                refund(db, user, job.app_slug, spec.cost)
            recovered += 1
        db.commit()
    if recovered:
        log.warning("Odzyskano %s zadań przerwanych przez restart", recovered)
    return recovered


def _looks_orphaned(job: Job, mine: set[str], dead_before: datetime,
                    never_started_before: datetime) -> bool:
    """Czy zadanie jest osierocone, a nie po prostu wykonywane gdzie indziej.

    Samo "wisi w stanie running" nie wystarczy: przy kilku procesach hubа to
    zwykle znaczy, że robi je sąsiad. Rozstrzyga znak życia - świeży stempel
    oznacza żywego właściciela, także wtedy, gdy to nie my.
    """
    if job.id in mine:
        return False                       # nasze, właśnie je wykonujemy

    beat = job.heartbeat_at
    if beat is not None:
        if beat.tzinfo is None:
            beat = beat.replace(tzinfo=timezone.utc)
        return beat < dead_before          # ostatni znak życia zbyt dawno

    # Brak stempla: zadanie sprzed wprowadzenia znaku życia albo takie, które
    # padło zanim zdążyło się ostemplować.
    created = job.created_at
    if created is None:
        return True
    if created.tzinfo is None:
        created = created.replace(tzinfo=timezone.utc)
    return created < never_started_before


def timeout_watchdog() -> int:
    """Zamyka zadania, które przekroczyły swój limit czasu.

    Wątku w Pythonie nie da się bezpiecznie zabić, więc nie udajemy, że to robimy.
    Zadanie zostaje oznaczone jako nieudane, próba wraca na licznik, a sam wątek
    dokończy się sam - klienty HTTP mają własne limity czasu, więc nie utknie
    na zawsze. To świadomy kompromis, nie przeoczenie.
    """
    closed = 0
    with session_scope() as db:
        running = db.query(Job).filter(Job.status == "running").all()
        for job in running:
            spec = get_app(job.app_slug)
            limit = int(getattr(spec, "timeout", 0) or DEFAULT_TIMEOUT) if spec else DEFAULT_TIMEOUT
            if _elapsed(job) <= limit:
                continue
            job.status = "error"
            job.error = f"Przekroczono limit czasu ({limit}s). Próba została zwrócona."
            job.finished_at = _now()
            user = db.get(User, job.user_id)
            if user and spec:
                refund(db, user, job.app_slug, spec.cost)
            closed += 1
        db.commit()
    return closed
