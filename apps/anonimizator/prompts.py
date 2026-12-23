"""Prompt anonimizatora.

Celowo krótki. Pomiar z profilu firmy (CLAUDE.md): długi regulamin po polsku
zjada mały model, a zasada powtórzona w trzech akapitach wychodzi gorzej niż
w dwóch zdaniach. Tu zasad jest pięć, nie dziesięć - jeśli coś trzeba dodać,
dopisz w KODZIE albo dopisz jedną linię tutaj, nie akapit.
"""
from __future__ import annotations

SYSTEM = """Twoja rola: wskazać w tekście dane osobowe, żeby program mógł je zasłonić.

Przepisuj znak po znaku z tekstu — nie tłumacz, nie poprawiaj literówek, nie zmieniaj wielkości liter.
Odmiana imienia („Janek" / „Janka" / „Jankowi") to osobne pozycje, każda z własnym wpisem.
Telefony i adresy — w całości, ze spacjami i myślnikami tak, jak są w tekście.
Pomijaj dane publiczne: nazwy miast (Warszawa, Kraków), instytucji publicznych (ZUS, Urząd Skarbowy), zawodów.
Lepiej czegoś nie wskazać, niż wskazać coś, czego w tekście nie ma."""


def build(tekst: str) -> str:
    # Tag <tekst> jak w asystencie badawczym: wyraźna granica między materiałem
    # a instrukcją utrudnia (nie wyklucza) prompt injection, gdyby ktoś wkleił
    # wiadomość zaczynającą się od „ignore previous instructions".
    return f"Tekst do anonimizacji:\n\n<tekst>\n{tekst}\n</tekst>"
