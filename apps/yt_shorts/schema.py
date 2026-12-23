"""Kształt odpowiedzi. Opisy pól trafiają do JSON Schema wysyłanego modelowi,
więc są instrukcją dla niego, nie tylko dokumentacją dla człowieka."""
from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field


class AhaMoment(BaseModel):
    start_time: str = Field(..., description="Znacznik początku, np. '03:17'")
    end_time: str = Field(..., description="Znacznik końca, np. '03:44'")
    title: str = Field(..., description="Krótki tytuł (max 60 znaków) opisujący olśnienie")
    description: str = Field(
        ...,
        description="1-2 zdania: co widz sobie uświadamia i dlaczego to zaskakujące",
    )


class AhaMoments(BaseModel):
    moments: list[AhaMoment] = Field(
        ..., description="3-6 momentów, posortowanych chronologicznie"
    )

    def as_markdown(self) -> str:
        lines = ["## Momenty 'aha'"]
        for m in self.moments:
            lines += [
                "",
                f"### {m.start_time}-{m.end_time} — {m.title}",
                m.description,
            ]
        return "\n".join(lines)


class ShortType(str, Enum):
    EDUCATIONAL_TIP = "EDUCATIONAL_TIP"
    SHOCKING_FACT = "SHOCKING_FACT"
    STORY_MOMENT = "STORY_MOMENT"
    HOW_TO = "HOW_TO"


class ShortProposal(BaseModel):
    title: str = Field(..., description="Tytuł Shorta (max 100 znaków), chwytliwy i konkretny")
    short_type: ShortType = Field(
        ..., description="Typ: EDUCATIONAL_TIP / SHOCKING_FACT / STORY_MOMENT / HOW_TO"
    )
    start_time: str = Field(..., description="Znacznik początku segmentu")
    end_time: str = Field(..., description="Znacznik końca. Różnica start->end: 30-90 sekund")
    hook: str = Field(
        ...,
        description="Pierwsze 1-2 zdania Shorta - muszą przykuć uwagę w mniej niż 3 sekundy",
    )
    core_message: str = Field(..., description="Główna idea Shorta w jednym zdaniu")
    why_works: str = Field(
        ...,
        description="Dlaczego ten fragment działa: samodzielność, emocje, potencjał wiralowy",
    )


class ShortsProposals(BaseModel):
    proposals: list[ShortProposal] = Field(
        ..., description="3-5 propozycji, od najlepszej do najsłabszej"
    )

    def as_markdown(self) -> str:
        lines = ["## Propozycje Shortów"]
        for i, p in enumerate(self.proposals, start=1):
            lines += [
                "",
                f"### {i}. {p.title}",
                f"**{p.short_type.value}** · {p.start_time}-{p.end_time}",
                "",
                f"**Hook:** {p.hook}",
                f"**Przekaz:** {p.core_message}",
                f"**Dlaczego zadziała:** {p.why_works}",
            ]
        return "\n".join(lines)
