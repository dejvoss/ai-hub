"""Prompt SEO. Schemat odpowiedzi opisuje `schema.py` - tutaj tylko zadanie."""
from __future__ import annotations

SYSTEM = (
    "Jesteś specjalistą od YouTube SEO. Piszesz po polsku, konkretnie, bez lania wody. "
    "Znaczniki czasu bierzesz wyłącznie z transkryptu - nigdy ich nie zmyślasz."
)

INSTRUCTION = (
    "Na podstawie transkryptu przygotuj komplet materiałów SEO: trzy tytuły "
    "(po jednym typu SEO, CLICKBAIT i HYBRID), opis złożony z haka, wprowadzenia, "
    "punktów kluczowych i zachęty, rozdziały ze znacznikami czasu oraz hashtagi. "
    "Jeśli transkrypt nie ma znaczników czasu, zwróć pustą listę rozdziałów."
)


def build(transcript: str) -> str:
    return f"{INSTRUCTION}\n\n---\n\n{transcript}"
