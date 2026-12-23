"""Krótkie formy z długiego nagrania - Shorty i momenty 'aha'.

Jedna apka, nie dwie: wejście jest to samo (transkrypt ze znacznikami czasu),
odbiorca ten sam, a hub liczy limit od uruchomienia - rozbicie na dwa kafelki
dałoby dwa razy więcej klikania i zero nowych możliwości.

Prompty siedzą w prompts.py, kształt odpowiedzi w schema.py. Tutaj zostaje
tylko decyzja, którego z nich użyć.
"""
from __future__ import annotations

from apps.yt_shorts import prompts
from apps.yt_shorts.schema import AhaMoments, ShortsProposals

TRYBY = {
    "shorts": (prompts.SHORTS_SYSTEM, ShortsProposals, "Propozycje Shortów"),
    "aha": (prompts.AHA_SYSTEM, AhaMoments, "Momenty 'aha'"),
}

MANIFEST = {
    "slug": "yt-shorts",
    "name": "YouTube Shorty",
    "description": "Znajduje w nagraniu fragmenty na Shorty i momenty zaskoczenia.",
    "icon": "🎬",
    "tag": "llm",
    "kind": "task",
    "cost": 1,
    "accepts": ["transcript", "subtitles"],
    "produces": "text",
    "uses": "llm",
    "inputs": [
        {
            "name": "transcript",
            "type": "textarea",
            "label": "Transkrypt ze znacznikami czasu",
            "rows": 12,
            "required": True,
            "fill_from_artifact": "content",
        },
        {
            "name": "tryb",
            "type": "select",
            "label": "Czego szukamy",
            "options": [
                {"value": "shorts", "label": "fragmentów na Shorty (30-90 s)"},
                {"value": "aha", "label": "momentów 'aha' - zaskoczeń i olśnień"},
            ],
            "default": "shorts",
        },
    ],
}


def run(ctx, inputs: dict) -> dict:
    transcript = (inputs.get("transcript") or "").strip()
    if not transcript:
        raise ValueError("Podaj transkrypt.")

    system, schema, tytul = TRYBY.get(inputs.get("tryb") or "shorts", TRYBY["shorts"])

    ctx.progress(0.2, "analizuję transkrypt")
    result = ctx.llm.structured(transcript, schema=schema, system=system)
    ctx.progress(1.0, "gotowe")

    znalezione = len(getattr(result, "proposals", None) or getattr(result, "moments", []))
    return {
        "type": "text",
        "title": tytul,
        "content": result.as_markdown(),
        "meta": {
            "tryb": tytul,
            "znalezionych": znalezione,
            "provider": getattr(ctx.llm, "name", "?"),
        },
    }
