"""Kolorowanka, krok 1: z tekstu robi listę scen.

Osobna apka od rysowania, bo to jest ten tani krok, który chce się obejrzeć
i poprawić. W wersji gradiowej służyła do tego edytowalna tabelka w środku
jednego długiego formularza; tutaj rolę tabelki gra artefakt - następna apka
wstawia go sobie do pola tekstowego, a Ty poprawiasz go przed generowaniem
obrazków. Efekt ten sam, a przy okazji lista scen zostaje w historii.
"""
from __future__ import annotations

from apps.color_scenes.prompts import SYSTEM, build
from apps.color_scenes.schema import Scenes

# Ta sama wartość co w apce od albumu. Obie apki mówią o TYM SAMYM bohaterze,
# więc różne wartości domyślne były po prostu pomyłką.
DOMYSLNY_BOHATER = "Zora, pies"

MANIFEST = {
    "slug": "color-scenes",
    "name": "Kolorowanka: sceny",
    "description": "Z opowiadania lub wpisu na bloga robi listę scen do kolorowanki.",
    "icon": "✏️",
    "tag": "llm",
    "kind": "task",
    "cost": 1,
    "accepts": ["text", "transcript"],
    "produces": "scenes",
    "uses": "llm",
    "inputs": [
        {
            "name": "story",
            "type": "textarea",
            "label": "Opowiadanie albo wpis na bloga",
            "rows": 10,
            "required": True,
            "fill_from_artifact": "content",
        },
        {
            "name": "hero",
            "type": "text",
            "label": "Bohater (imię i krótki opis)",
            "default": DOMYSLNY_BOHATER,
        },
        {
            "name": "count",
            "type": "select",
            "label": "Ile stron",
            "options": [{"value": str(n), "label": str(n)} for n in (3, 5, 8, 10)],
            "default": "5",
        },
    ],
}


def run(ctx, inputs: dict) -> dict:
    story = (inputs.get("story") or "").strip()
    if not story:
        raise ValueError("Wklej tekst, z którego mam wymyślić sceny.")

    hero = (inputs.get("hero") or DOMYSLNY_BOHATER).strip()
    try:
        count = max(1, min(10, int(inputs.get("count") or 5)))
    except ValueError:
        count = 5

    system = SYSTEM.replace("{hero_en}", "The character from the reference image")
    pytanie = build(story, hero, count)

    # Widać, o co pytamy - tak samo jak w wyszukiwarce źródeł. Jedno wywołanie
    # modelu, więc nie ma czego strumieniować, ale sam prompt jest tym, co przy
    # dopracowywaniu scen chce się zobaczyć najbardziej.
    ctx.emit(f"bohater: {hero}\nscen: {count}\n\n--- instrukcja ---\n{system.strip()}\n")
    ctx.emit(f"\n--- pytanie ---\n{pytanie.strip()[:1200]}\n\n")

    ctx.progress(0.2, "wymyślam sceny")
    result = ctx.llm.structured(pytanie, schema=Scenes, system=system)
    ctx.emit("--- odpowiedź ---\n" + result.as_lines() + "\n")
    ctx.progress(1.0, "gotowe")

    return {
        "type": "scenes",
        "title": f"Sceny: {hero}",
        # W `content` idą SAME sceny. Ta treść wpada wprost do pola tekstowego
        # albumu, a tamten parsuje ją linia po linii - dopisany tu prompt
        # zamieniłby się w kilka fikcyjnych scen do narysowania.
        "content": result.as_lines(),
        "meta": {
            "bohater": hero,
            "scen": len(result.scenes),
            "provider": getattr(ctx.llm, "name", "?"),
            # Prompt zostaje przy wyniku, bo sceny poprawia się iteracyjnie
            # i po godzinach nie wiadomo, co dało akurat TEN zestaw. Metadane,
            # nie treść - treść jest chainowana do albumu.
            "instrukcja": system.strip(),
            "pytanie": pytanie.strip(),
        },
    }
