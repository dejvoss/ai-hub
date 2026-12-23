"""Kształt storyboardu. Opisy pól to instrukcja dla modelu."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

# Zamknięte listy idą jako `Literal` do typu, nie jako prośba w prompcie -
# inaczej model wymyśli czwarte miejsce na dymek i krok trzeci się o to wywróci.
PROPORCJE = Literal["9:16", "1:1", "16:9"]
MIEJSCE_DYMKA = Literal["góra", "dół", "lewa", "prawa"]


class Kadr(BaseModel):
    prompt: str = Field(
        ...,
        description=(
            "Opis kadru PO ANGIELSKU dla modelu obrazowego: co widać, światło, "
            "pora dnia, wygląd bohatera. Kończy się frazą 'no text'. "
            "Bez nazw firm i bez napisów w kadrze."
        ),
    )
    proporcje: PROPORCJE = Field(
        "9:16", description="Odcinek to reel, więc domyślnie pionowo"
    )
    dymek: MIEJSCE_DYMKA = Field(
        "góra", description="Gdzie zostawić wolne miejsce na dymek z dialogiem"
    )


class Storyboard(BaseModel):
    kadry: list[Kadr] = Field(..., description="Po jednym kadrze na scenę, w tej samej kolejności")
