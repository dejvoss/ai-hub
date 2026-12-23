"""Kształt odpowiedzi tłumacza. Opisy pól trafiają do JSON Schema wysyłanego
modelowi, więc są instrukcją, nie tylko dokumentacją."""
from __future__ import annotations

from pydantic import BaseModel, Field


class TranslatedCue(BaseModel):
    index: int = Field(..., description="Numer wpisu - przepisz z wejścia bez zmian")
    start: str = Field(..., description="Początek, przepisz dokładnie, np. '00:00:03,000'")
    end: str = Field(..., description="Koniec, przepisz dokładnie, np. '00:00:08,120'")
    text: str = Field(..., description="Przetłumaczony tekst wpisu, w naturalnym stylu napisów")


class TranslatedChunk(BaseModel):
    cues: list[TranslatedCue] = Field(
        ..., description="Wszystkie wpisy z wejścia, w tej samej kolejności i liczbie"
    )


class TranslatedText(BaseModel):
    """Tłumaczenie zwykłego tekstu. Jedno pole, ale nie `complete()`:

    prośba o samo tłumaczenie kończy się co którymś razem uprzejmym wstępem
    („Oto tłumaczenie:"), a taki wstęp wchodzi potem do artefaktu i do apki,
    która go przyjmie. Pole w schemacie odcina to bez ponawiania.
    """

    tekst: str = Field(
        ...,
        description="Samo tłumaczenie, bez wstępu i bez komentarza. Zachowaj "
        "podział na akapity i puste linie dokładnie jak w oryginale.",
    )
