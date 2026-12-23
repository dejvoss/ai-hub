"""Prompty żyją w apce, nie w core.

Reguła: przenosisz coś do core dopiero przy DRUGIM realnym użyciu.
Jeśli generator promptów okaże się potrzebny też w trenerze NVC -
wtedy powstanie core/prompts.py. Nie wcześniej.
"""
from __future__ import annotations

FORMATS = {
    "summary": {
        "label": "Streszczenie",
        "instruction": (
            "Streść tekst w 5-8 punktach. Zachowaj konkrety: liczby, nazwy, "
            "ustalenia. Pomiń dygresje i powtórzenia."
        ),
    },
    "post": {
        "label": "Post na LinkedIn",
        "instruction": (
            "Napisz post na LinkedIn: 150-250 słów, mocne pierwsze zdanie, "
            "jedna główna myśl, akapity po 1-2 zdania, na końcu pytanie do "
            "czytelnika. Bez hashtagów i bez emoji."
        ),
    },
    "newsletter": {
        "label": "Newsletter",
        "instruction": (
            "Napisz sekcję newslettera: temat wiadomości, krótki wstęp, "
            "3-4 śródtytuły z treścią, zakończenie z jednym wezwaniem do działania."
        ),
    },
    "email": {
        "label": "E-mail",
        "instruction": (
            "Napisz wiadomość e-mail. Zacznij od linii 'Temat: ...' - krótkiego, "
            "konkretnego, bez ogólników w rodzaju 'Podsumowanie spotkania'. "
            "Potem zwrot grzecznościowy, a w PIERWSZYM zdaniu treści napisz "
            "wprost, po co piszesz - odbiorca ma to wiedzieć, zanim przewinie. "
            "Dalej 3-6 zdań konkretów, akapity po 1-2 zdania. Zakończ jednym "
            "wezwaniem do działania: co ma zrobić i do kiedy. Podpis zostaw jako "
            "[Twoje imię]. Bez emoji, bez ozdobników, bez 'mam nadzieję, że "
            "wiadomość zastanie Cię w dobrym zdrowiu'."
        ),
    },
    "notes": {
        "label": "Notatka ze spotkania",
        "instruction": (
            "Zrób notatkę: Ustalenia, Decyzje, Zadania (kto - co - termin), "
            "Otwarte kwestie. Jeśli czegoś nie ma w tekście, napisz 'brak'."
        ),
    },
}

SYSTEM = (
    "Jesteś polskim copywriterem. Piszesz zwięźle i konkretnie. "
    "Nie dodajesz faktów, których nie ma w materiale źródłowym. "
    "Odpowiadasz wyłącznie gotowym tekstem, bez komentarza od siebie."
)


def build_prompt(source: str, fmt: str, tone: str | None = None) -> tuple[str, str]:
    spec = FORMATS.get(fmt, FORMATS["summary"])
    tone_line = f"\nTon wypowiedzi: {tone}." if tone else ""
    prompt = (
        f"{spec['instruction']}{tone_line}\n\n"
        f"--- MATERIAŁ ŹRÓDŁOWY ---\n{source}\n--- KONIEC ---"
    )
    return SYSTEM, prompt
