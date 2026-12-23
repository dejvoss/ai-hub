"""Kontrakt providerów.

Apka woła ctx.llm.complete(...) i nie ma pojęcia, czy pod spodem jest
Ollama na Twoim sprzęcie, czy OpenAI w chmurze. To jest cała sztuczka
z 'inaczej lokalnie, inaczej w chmurze' - jedna warstwa, nie dwie apki.
"""
from __future__ import annotations

import os

from dataclasses import dataclass, field
from typing import Protocol

import httpx

# Ile czekamy na SAMO nawiązanie połączenia. Osobno od limitu na odpowiedź,
# bo to dwie różne awarie: model może liczyć pięć minut i to jest normalne,
# ale gniazdo, które nie otworzyło się w dziesięć sekund, już się nie otworzy.
# Bez tego rozdziału zapora porzucająca pakiety wyglądała jak wolny model:
# zadanie wisiało pełne 300 s, po czym mówiło "nie udało się połączyć".
LIMIT_POLACZENIA_S = float(os.getenv("HUB_CONNECT_TIMEOUT", "10"))


def limit_czasu(calosc: float) -> httpx.Timeout:
    """Limit dla httpx: krótki na połączenie, długi na odpowiedź."""
    return httpx.Timeout(calosc, connect=LIMIT_POLACZENIA_S)


@dataclass
class Transcript:
    text: str
    language: str | None = None
    segments: list = field(default_factory=list)


class LLMProvider(Protocol):
    name: str

    def complete(self, prompt: str, *, system: str | None = None, **kw) -> str: ...

    def chat(self, messages: list[dict], **kw) -> str: ...

    def structured(self, prompt: str, *, schema, system: str | None = None, **kw):
        """Zwraca instancję `schema` (modelu Pydantic), a nie tekst.

        Apka deklaruje kształt odpowiedzi modelem i dostaje obiekt, który ma
        już właściwe pola i typy. Bez tego każda apka parsowałaby tekst sama.
        Implementacja w core/providers/structured.py.
        """
        ...


class ASRProvider(Protocol):
    name: str

    def transcribe(self, path: str, *, language: str | None = None, **kw) -> Transcript: ...
