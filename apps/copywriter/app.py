"""Copywriter - druga apka wzorcowa.

Ważne: 'accepts' zawiera 'transcript'. Dzięki temu pod każdą transkrypcją
pojawi się przycisk "wyślij do copywritera". Apki nie wiedzą o sobie nawzajem -
hub kojarzy je po typach artefaktów.
"""
from __future__ import annotations

from apps.copywriter.prompts import FORMATS, build_prompt

MANIFEST = {
    "slug": "copywriter",
    "name": "Copywriter",
    "description": "Przerabia dowolny tekst na e-mail, post, newsletter, "
                   "streszczenie lub notatkę.",
    "icon": "✍",
    "tag": "llm",
    "kind": "task",
    "cost": 1,
    "accepts": ["transcript", "text"],
    "produces": "text",
    "uses": "llm",
    "inputs": [
        {
            "name": "source_text",
            "type": "textarea",
            "label": "Tekst źródłowy",
            "rows": 10,
            "required": True,
            # hub wypełni to polem treści artefaktu, jeśli przyjdziesz
            # tu przyciskiem "wyślij do..."
            "fill_from_artifact": "content",
        },
        {
            "name": "format",
            "type": "select",
            "label": "Format wyjściowy",
            "options": [{"value": k, "label": v["label"]} for k, v in FORMATS.items()],
            "default": "summary",
        },
        {
            "name": "tone",
            "type": "text",
            "label": "Ton (opcjonalnie)",
            # Przy e-mailu to jest miejsce na powiedzenie, DO KOGO piszemy -
            # ta sama treść inaczej brzmi do klienta, a inaczej do zespołu.
            "placeholder": "np. rzeczowy · ciepły · do klienta, formalnie",
            "required": False,
        },
    ],
}


def run(ctx, inputs: dict) -> dict:
    source = (inputs.get("source_text") or "").strip()
    if not source:
        raise ValueError("Podaj tekst źródłowy.")

    fmt = inputs.get("format", "summary")
    system, prompt = build_prompt(source, fmt, inputs.get("tone"))

    # Wzorzec ze strumieniowaniem: użytkownik widzi tekst pojawiający się
    # na bieżąco, zamiast wpatrywać się w kręciołek. To, co w Gradio dawał yield.
    ctx.progress(0.1, "wysyłam do modelu")
    chunks = []
    for piece in ctx.llm.stream(prompt, system=system, temperature=0.7):
        chunks.append(piece)
        ctx.emit(piece)
    output = "".join(chunks).strip()
    ctx.progress(1.0, "gotowe")

    return {
        "type": "text",
        "title": f"{FORMATS.get(fmt, {}).get('label', fmt)}",
        "content": output,
        "meta": {
            "format": fmt,
            "tone": inputs.get("tone") or None,
            "provider": getattr(ctx.llm, "name", "?"),
            "source_chars": len(source),
        },
    }
