"""Odczyt pomiarów zapisanych przez `scripts/leaderboard.py`.

Sam pomiar robi skrypt - świadomie, bo trwa minuty i kosztuje. Tutaj jest
tylko czytanie tego, co zostało zmierzone.

Dlaczego to w ogóle da się pokazać w panelu, skoro `core` NIGDY nie importuje
apek: plik z wynikami opisuje sam siebie. Runner zapisuje przy każdym wierszu
nazwę zadania i nazwę metryki głównej, więc panel rysuje tabelę apki, o której
nie wie nic poza tym, co przeczytał z JSON-a.
"""
from __future__ import annotations

import json
import logging
import statistics
from dataclasses import dataclass, field
from pathlib import Path

from core.config import DATA_DIR

log = logging.getLogger(__name__)

KATALOG = DATA_DIR / "leaderboard"


@dataclass
class Wynik:
    """Jeden pomiar: jeden model na jednym materiale, uśredniony z przebiegów."""

    model: str
    mediana: float
    najmniej: float
    najwiecej: float
    przebiegi: int
    bledy: int
    sekundy: float
    kiedy: str

    @property
    def rozrzut(self) -> str:
        """Jedna liczba kłamie - qwen dał kolejno 6, 3 i 3."""
        if self.przebiegi < 2 or self.najmniej == self.najwiecej:
            return ""
        return f"{self.najmniej:g}–{self.najwiecej:g}"


@dataclass
class Zadanie:
    slug: str
    nazwa: str
    glowna: str
    materialy: dict[str, list[Wynik]] = field(default_factory=dict)


def _wiersze(plik: Path) -> list[dict]:
    try:
        return json.loads(plik.read_text(encoding="utf-8")).get("przebiegi", [])
    except Exception:
        log.exception("Nie udało się odczytać wyników z %s", plik)
        return []


def zadania(katalog: Path | None = None) -> list[Zadanie]:
    """Wszystkie zmierzone zadania, najlepszy model na górze.

    Z historii bierzemy dla każdej pary (materiał, model) **ostatni** wpis,
    a nie średnią ze wszystkich. Powód: między pomiarami zmienia się prompt,
    więc uśrednianie starego z nowym pokazywałoby liczbę, której nigdy nie
    było. Historia zostaje w pliku - tu pokazujemy stan na dziś.
    """
    katalog = katalog or KATALOG
    if not katalog.is_dir():
        return []

    wynik: list[Zadanie] = []
    for plik in sorted(katalog.glob("*.json")):
        najnowsze: dict[tuple[str, str], dict] = {}
        zadanie = Zadanie(slug=plik.stem, nazwa=plik.stem, glowna="wynik")

        wiersze = _wiersze(plik)
        zadanie.nazwa = next((w["nazwa"] for w in wiersze if w.get("nazwa")), zadanie.slug)
        # Starsze pliki nie znały pola `glowna`. Zgadujemy wtedy z pierwszego
        # wiersza, który W OGÓLE coś zmierzył - wiersz modelu, który poległ
        # na schemacie, ma metryki puste i nie powie nam nic o nazwie.
        zadanie.glowna = next(
            (w["glowna"] for w in wiersze if w.get("glowna")),
            next((k for w in wiersze for k in (w.get("metryki") or {})), "wynik"),
        )

        for w in wiersze:
            klucz = (w.get("material", "?"), w.get("model", "?"))
            poprzedni = najnowsze.get(klucz)
            if poprzedni is None or str(w.get("kiedy", "")) >= str(poprzedni.get("kiedy", "")):
                najnowsze[klucz] = w

        for (material, model), w in najnowsze.items():
            wartosci = [float(x) for x in (w.get("metryki") or {}).get(zadanie.glowna, [])]
            zadanie.materialy.setdefault(material, []).append(
                Wynik(
                    model=model,
                    mediana=statistics.median(wartosci) if wartosci else -1,
                    najmniej=min(wartosci) if wartosci else -1,
                    najwiecej=max(wartosci) if wartosci else -1,
                    przebiegi=len(wartosci),
                    bledy=int(w.get("bledy") or 0),
                    sekundy=float(w.get("sekundy") or 0),
                    kiedy=str(w.get("kiedy", ""))[:10],
                )
            )

        for lista in zadanie.materialy.values():
            lista.sort(key=lambda x: x.mediana, reverse=True)
        if zadanie.materialy:
            wynik.append(zadanie)
    return wynik
