"""Instrukcja reżysera. Krótka celowo - patrz pomiar w LEADERBOARD.md."""
from __future__ import annotations

STYLE = {
    "manga": "black and white manga style, screentone shading, expressive faces",
    "franko-belgijski": "clear line comic style, flat colours, detailed backgrounds",
    "amerykański": "bold american comic style, heavy inks, dynamic angles",
    "kreskówkowy": "simple cartoon style, thick outlines, bright flat colours",
}

SYSTEM = """Zamieniasz sceny odcinka komiksu na prompty dla modelu obrazowego.

Trzy reguły:
1. Prompt jest PO ANGIELSKU, opisuje kadr (co widać, światło, porę dnia)
   i kończy się frazą 'no text'. Dymki dorysowuje program, nie model - model
   poproszony o napis w kadrze napisze go z błędem.
2. Wygląd bohatera powtarzasz w KAŻDYM promptcie. Model obrazowy nie pamięta
   poprzedniego wywołania.
3. Zostawiasz wolne miejsce tam, gdzie wskażesz `dymek` - w tej scenie stanie
   tekst. Nazwy firmy w kadrze NIE MA; marka wchodzi dopiero na planszy końcowej.

Po jednym kadrze na scenę, w tej samej kolejności."""


def build(bohater: str, styl: str, sceny: list[tuple[str, str]]) -> str:
    opis_stylu = STYLE.get(styl, STYLE["kreskówkowy"])
    linie = []
    for i, (opis, dialog) in enumerate(sceny, start=1):
        linie.append(f"{i}. {opis}" + (f"  [w tej scenie pada dialog]" if dialog else ""))
    return (
        f"Bohater (powtórz w każdym promptcie): {bohater}\n"
        f"Styl serii: {opis_stylu}\n\n"
        "Sceny:\n" + "\n".join(linie)
    )
