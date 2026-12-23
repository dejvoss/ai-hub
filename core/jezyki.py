"""Języki wyszukiwania - wspólne dla asystenta badawczego i wyszukiwarki źródeł.

W `core`, bo czytają to DWIE apki, a apki nie importują się nawzajem. Nie ma
tu żadnej logiki poza normalizacją: kody przychodzą z formularza, czyli od
użytkownika, i trafiają do promptu oraz do zapytań wyszukiwarki.
"""
from __future__ import annotations

# Kolejność jest kolejnością w formularzu. Nie alfabetyczna - najpierw to,
# czego używa się najczęściej.
JEZYKI = [
    {"value": "pl", "label": "polski"},
    {"value": "en", "label": "angielski"},
    {"value": "de", "label": "niemiecki"},
    {"value": "fr", "label": "francuski"},
    {"value": "es", "label": "hiszpański"},
    {"value": "it", "label": "włoski"},
    {"value": "uk", "label": "ukraiński"},
    {"value": "cs", "label": "czeski"},
]

KODY = {j["value"] for j in JEZYKI}
NAZWY = {j["value"]: j["label"] for j in JEZYKI}

# Domyślnie polski i angielski: pytanie zwykle pada po polsku, a materiały
# techniczne i naukowe publikuje się po angielsku.
DOMYSLNE = ["pl", "en"]

# Każdy język to osobne wyszukiwanie przy szukaniu i osobna próba przy
# weryfikacji, więc koszt rośnie z nimi wprost. Powyżej czterech przestaje
# się to opłacać - te same strony wracają w kolejnych językach.
MAKS = 4


def normalizuj(wybrane) -> list[str]:
    """Kody z formularza -> lista, którą można podać modelowi.

    Odsiewamy kody spoza listy (pole formularza to dane od użytkownika),
    duplikaty i nadmiar. Pusty wybór oznacza wartości domyślne, a nie brak
    wyszukiwania - inaczej odznaczenie wszystkiego cicho psułoby apkę.
    """
    if isinstance(wybrane, str):
        wybrane = wybrane.split(",")
    czyste = [k.strip().lower() for k in (wybrane or []) if k and k.strip().lower() in KODY]
    bez_powtorzen = list(dict.fromkeys(czyste))
    return bez_powtorzen[:MAKS] or list(DOMYSLNE)


def opis(kody: list[str]) -> str:
    """Do promptu: 'pl (polski), en (angielski)'."""
    return ", ".join(f"{k} ({NAZWY.get(k, k)})" for k in kody)
