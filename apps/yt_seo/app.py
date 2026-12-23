"""SEO dla YouTube - apka wzorcowa dla odpowiedzi strukturalnych.

Różnica wobec copywritera: tam wynikiem jest tekst, więc wystarczy
`ctx.llm.complete()`. Tutaj wynik ma kształt - trzy tytuły z typami, rozdziały
ze znacznikami czasu, lista hashtagów - i chcemy go dostać jako obiekt, a nie
zgadywać z markdowna. Stąd `ctx.llm.structured(..., schema=SeoResult)`.

Apka nie wie, czy pod spodem jest Ollama, OpenAI czy atrapa, ani jak który
z nich wymusza JSON. To robi warstwa providera.
"""
from __future__ import annotations

from apps.yt_seo.prompts import SYSTEM, build
from apps.yt_seo.schema import SeoResult

MANIFEST = {
    "slug": "yt-seo",
    "name": "YouTube SEO",
    "description": "Z transkryptu robi tytuły, opis, rozdziały i hashtagi.",
    "icon": "🔍",
    "kind": "task",
    "cost": 1,
    "accepts": ["transcript"],
    "produces": "text",
    "uses": "llm",
    "inputs": [
        {
            "name": "transcript",
            "type": "textarea",
            "label": "Transkrypt (najlepiej ze znacznikami czasu)",
            "rows": 12,
            "required": True,
            "fill_from_artifact": "content",
        },
    ],
}


def run(ctx, inputs: dict) -> dict:
    transcript = (inputs.get("transcript") or "").strip()
    if not transcript:
        raise ValueError("Podaj transkrypt.")

    ctx.progress(0.2, "analizuję transkrypt")
    result = ctx.llm.structured(build(transcript), schema=SeoResult, system=SYSTEM)
    ctx.progress(1.0, "gotowe")

    return {
        "type": "text",
        "title": next((t.title for t in result.titles if t.kind.value == "HYBRID"), "SEO"),
        "content": result.as_markdown(),
        "meta": {
            "provider": getattr(ctx.llm, "name", "?"),
            "tytulow": len(result.titles),
            "rozdzialow": len(result.chapters),
            "hashtagow": len(result.hashtags),
        },
    }
