"""Kształt listy scen. Opisy pól to instrukcja dla modelu."""
from __future__ import annotations

from pydantic import BaseModel, Field


class Scene(BaseModel):
    title: str = Field(
        ...,
        description="Tytuł strony po polsku, 3-6 słów, zaczyna się od imienia bohatera",
    )
    action: str = Field(
        ...,
        description=(
            "Opis sceny po angielsku, zaczynający się od czasownika -ing, "
            "np. 'sitting on the edge of an observation deck with a panoramic city view'"
        ),
    )


class Scenes(BaseModel):
    scenes: list[Scene] = Field(..., description="Lista scen do kolorowanki")

    def as_lines(self) -> str:
        """Format 'Tytuł | opis' - jedna scena na linię.

        Wynik trafia do pola tekstowego następnej apki, więc musi być czytelny
        dla człowieka i trywialny do rozłożenia z powrotem. To jest ten moment,
        w którym poprawiasz albo wyrzucasz scenę, ZANIM zapłacisz za obrazki.
        """
        return "\n".join(f"{s.title} | {s.action}" for s in self.scenes)
