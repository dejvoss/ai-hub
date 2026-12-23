"""Kształt odpowiedzi SEO. To jest kontrakt z modelem.

Opisy pól (`description`) trafiają do JSON Schema wysyłanego providerowi,
więc są instrukcją dla modelu, nie tylko dokumentacją dla człowieka.
"""
from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field


class TitleType(str, Enum):
    SEO = "SEO"
    CLICKBAIT = "CLICKBAIT"
    HYBRID = "HYBRID"


class Title(BaseModel):
    title: str = Field(..., description="Propozycja tytułu, maksymalnie 70 znaków")
    kind: TitleType = Field(..., description="Typ tytułu: SEO, CLICKBAIT albo HYBRID")


class Chapter(BaseModel):
    time: str = Field(..., description="Znacznik czasu MM:SS lub HH:MM:SS, wzięty z transkryptu")
    title: str = Field(..., description="Nazwa rozdziału, 3-5 słów")


class SeoResult(BaseModel):
    titles: list[Title] = Field(..., description="Dokładnie trzy tytuły: po jednym każdego typu")
    hook: str = Field(..., description="Pierwsze 1-2 zdania opisu, mają przyciągnąć uwagę")
    summary: str = Field(..., description="Wprowadzenie do tematu, 2-3 zdania")
    key_points: list[str] = Field(..., description="5-8 punktów z konkretami z nagrania")
    cta: str = Field(..., description="Zachęta do subskrypcji, jedno zdanie")
    chapters: list[Chapter] = Field(..., description="5-12 rozdziałów; pusta lista, gdy brak znaczników czasu")
    hashtags: list[str] = Field(..., description="10-15 hashtagów bez znaku #, CamelCase dla wielowyrazowych")

    def as_markdown(self) -> str:
        """Wersja do wklejenia w YouTube Studio."""
        lines = ["## Tytuły"]
        lines += [f"- **{t.kind.value}**: {t.title}" for t in self.titles]
        lines += ["", "## Opis", self.hook, "", self.summary, ""]
        lines += [f"- {p}" for p in self.key_points]
        lines += ["", self.cta]
        if self.chapters:
            lines += ["", "## Rozdziały"]
            lines += [f"{c.time} - {c.title}" for c in self.chapters]
        lines += ["", "## Hashtagi", " ".join(f"#{h}" for h in self.hashtags)]
        return "\n".join(lines)
