"""Osiem pól, którymi hub opisuje firmę - wspólny słownik trzech apek.

W `core` WYŁĄCZNIE dlatego, że czytają to trzy apki: `company_profile` pisze,
a `comics_script` i `ad_concepts` czytają. Przy jednej zostałoby u niej -
to ta sama zasada, co przy `core/zrodla.py` i `core/jezyki.py`.

Mechanizm jest tu, znaczenie zostaje w apkach: `core` wie, że pól jest osiem
i jak wyglądają w tekście, ale nie wie nic o tym, że z `jaki_problem` robi się
oś serii komiksowej, a z `jak_wyglada_rozwiazanie` ostatni kadr.
"""
from __future__ import annotations

# Kolejność ma znaczenie: tak wychodzą w treści artefaktu i tak czyta je człowiek.
# Osiem, nie siedem - „co dostaje zadowolony klient" i „jak wygląda przykładowe
# rozwiązanie" to dwie różne rzeczy: pierwsza jest pointą, druga obrazkiem.
POLA: tuple[str, ...] = (
    "co_sprzedaje",
    "kto_klient",
    "jaki_problem",
    "kiedy_sie_pojawia",
    "co_dostaje_klient",
    "jak_wyglada_rozwiazanie",
    "czego_nie_wolno",
    "marka",
)

ETYKIETY: dict[str, str] = {
    "co_sprzedaje": "co firma sprzedaje",
    "kto_klient": "kto jest klientem — czyj problem rozwiązuje",
    "jaki_problem": "jaki problem rozwiązuje",
    "kiedy_sie_pojawia": "kiedy ten problem się pojawia",
    "co_dostaje_klient": "co dostaje zadowolony klient",
    "jak_wyglada_rozwiazanie": "jak wygląda przykładowe rozwiązanie",
    "czego_nie_wolno": "czego nie wolno — z kogo nie żartować, czego nie obiecywać",
    "marka": "marka na planszę końcową",
}


def wczytaj(tekst: str) -> dict[str, str]:
    """Linie „klucz: wartość" na słownik ośmiu pól (brakujące = pusty string).

    Linia spoza listy jest ignorowana, a nie traktowana jak błąd: ten tekst
    człowiek edytuje ręcznie w polu formularza i ma prawo dopisać sobie
    notatkę albo zostawić nagłówek.
    """
    wynik = {k: "" for k in POLA}
    for linia in (tekst or "").splitlines():
        klucz, _, wartosc = linia.partition(":")
        klucz = klucz.strip().lower()
        if klucz in wynik and wartosc.strip():
            wynik[klucz] = wartosc.strip()
    return wynik


def opis(pola: dict[str, str], pomin: tuple[str, ...] = ()) -> str:
    """Wypełnione pola jako lista dla promptu. Puste pomijamy - model
    poinformowany, że czegoś nie wiemy, zaczyna to zgadywać."""
    return "\n".join(
        f"- {ETYKIETY[k]}: {v}" for k, v in pola.items()
        if v and k in ETYKIETY and k not in pomin
    )
