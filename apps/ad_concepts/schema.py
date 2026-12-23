"""Kształt konceptów reklamowych."""
from __future__ import annotations

from pydantic import BaseModel, Field


class Wariant(BaseModel):
    naglowek: str = Field(
        ...,
        description="Do 40 znaków. Ten napis dorysuje program na gotowym obrazku",
    )
    tekst: str = Field(..., description="Jedno zdanie pod nagłówkiem, do 90 znaków")
    cta: str = Field(..., description="Wezwanie do działania, do 20 znaków, np. 'Zobacz model'")
    wizual: str = Field(
        ...,
        description=(
            "Brief dla modelu obrazowego PO ANGIELSKU: kadr, światło, tło, nastrój. "
            "Opisujesz KADR, nie produkt - produkt przyjdzie ze zdjęcia. "
            "Kończysz frazą 'no text'."
        ),
    )


class Koncepty(BaseModel):
    # Limitów długości NIE wymuszamy typem: program zawija tekst, więc dłuższy
    # nagłówek jest brzydki, a nie niemożliwy - a twardy `max_length` paliłby
    # trzy próby walidacji na czymś, co da się po prostu poprawić w polu.
    warianty: list[Wariant] = Field(..., description="Różne od siebie, nie parafrazy jednego")
