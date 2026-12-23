"""Instrukcja dla konceptów reklamowych. Krótka celowo - patrz LEADERBOARD.md."""
from __future__ import annotations

TONY = ("rzeczowy", "ciepły", "żartobliwy", "prestiżowy")

SYSTEM = """Układasz warianty reklamy produktu. Każdy wariant to nagłówek,
zdanie pod nim, wezwanie do działania i brief wizualny.

Cztery reguły:
1. Nagłówek i CTA **dorysuje program** na gotowym obrazku, nie model obrazowy.
   Dlatego mają być krótkie: nagłówek do 40 znaków, CTA do 20.
2. `wizual` jest PO ANGIELSKU i opisuje KADR - światło, tło, nastrój, porę dnia.
   Nie opisuj produktu: produkt przyjdzie ze zdjęcia, które wgra użytkownik.
   Kończy się frazą 'no text'.
3. Zostaw w kadrze wolne miejsce u góry i u dołu - tam stanie tekst.
4. Warianty mają się RÓŻNIĆ: inny kąt, inna obietnica, inny moment z życia
   klienta. Pięć parafraz jednego zdania to jeden wariant, nie pięć.

Nie obiecujesz tego, czego firma nie obiecuje."""


def build(pola: dict, odbiorca: str, ton: str, ile: int, wlasny_opis: str = "") -> str:
    from core.profil_firmy import opis

    czesci = [opis(pola)] if any(pola.values()) else []
    if wlasny_opis:
        czesci.append(f"Dodatkowo o produkcie:\n{wlasny_opis}")
    if odbiorca:
        czesci.append(f"Do kogo mówimy: {odbiorca}")
    czesci.append(f"Ton: {ton}")
    czesci.append(f"Ile wariantów: {ile}")
    return "\n\n".join(czesci)
