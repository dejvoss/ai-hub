"""Komiks, krok 2: reżyser. Ze scen robi prompty obrazowe.

Dlaczego to osobna apka, a nie kawałek rysowania: w kolorowance prompt
powstaje w środku apki rysującej i jest tam na miejscu - to jeden `STYLE`
plus opis sceny. Tutaj prompt jest DECYZJĄ TWÓRCZĄ: to on rozstrzyga, czy
Rysiek stoi w deszczu, czy w świetle latarni. Decyzje twórcze mają w tym
hubie własny artefakt, żeby dało się je poprawić, ZANIM zapłaci się za
obrazki - tak samo, jak sceny kolorowanki stoją przed albumem.

Drugi powód jest praktyczny: to tutaj dopracowuje się styl serii, a każde
kółko przez apkę rysującą kosztuje kilkanaście wywołań modelu obrazowego.
"""
from __future__ import annotations

import re

from apps.comics_director.prompts import STYLE, SYSTEM, build
from apps.comics_director.schema import Storyboard

MANIFEST = {
    "slug": "comics-director",
    "name": "Komiks: reżyser",
    "description": "Z odcinka robi prompty obrazowe — po jednym na scenę, "
                   "z miejscem na dymek. Nic nie rysuje.",
    "icon": "🎬",
    "tag": "llm",
    "kind": "task",
    "cost": 1,
    # `scenes` i `text` też, żeby dało się wejść w środek potoku z ręcznie
    # napisanym scenariuszem - playground ma na to pozwalać.
    "accepts": ["comic-episode", "scenes", "text"],
    "produces": "comic-prompts",
    "uses": "llm",
    "inputs": [
        {
            "name": "odcinek",
            "type": "textarea",
            "label": "Sceny odcinka — jedna na linię, w formacie: opis | POSTAĆ: kwestia",
            "rows": 12,
            "required": True,
            "fill_from_artifact": "content",
        },
        {
            "name": "bohater",
            "type": "text",
            "label": "Bohater — wygląd powtarzany w każdym kadrze",
            "required": True,
            "fill_from_artifact": "meta.bohater",
        },
        {
            "name": "styl",
            "type": "select",
            "label": "Styl serii",
            "options": [{"value": k, "label": k} for k in STYLE],
            "default": "kreskówkowy",
        },
    ],
}


def parsuj_sceny(tekst: str) -> list[tuple[str, str]]:
    """Linie „N. opis | DIALOG" na pary (opis, dialog).

    Nagłówki `## Odcinek N` przepuszczamy: artefakt scenarzysty bywa serią,
    a człowiek i tak kasuje z pola to, czego nie chce rysować. Linia bez
    kreski to sama scena bez dialogu - parser nie ma prawa się o to wywrócić,
    bo ten tekst jest poprawiany ręcznie.
    """
    sceny = []
    for linia in (tekst or "").splitlines():
        linia = linia.strip()
        if not linia or linia.startswith("#"):
            continue
        linia = re.sub(r"^\d+[.)]\s*", "", linia)
        opis, _, dialog = linia.partition("|")
        if opis.strip():
            sceny.append((opis.strip(), dialog.strip()))
    return sceny


def run(ctx, inputs: dict) -> dict:
    sceny = parsuj_sceny(inputs.get("odcinek"))
    if not sceny:
        raise ValueError(
            "Nie widzę scen. Każda linia to jedna scena, w formacie: opis | POSTAĆ: kwestia."
        )
    if len(sceny) > 24:
        raise ValueError("Ponad 24 sceny naraz - podziel na odcinki, inaczej rysowanie "
                         "będzie trwało godzinę i kosztowało tyle samo.")

    bohater = (inputs.get("bohater") or "").strip()
    if not bohater:
        raise ValueError("Podaj bohatera — bez niego model narysuje kogoś innego na każdym kadrze.")
    styl = inputs.get("styl") or "kreskówkowy"

    pytanie = build(bohater, styl, sceny)
    ctx.emit(f"--- instrukcja ---\n{SYSTEM.strip()}\n")
    ctx.emit(f"\n--- zlecenie ---\n{pytanie}\n\n")

    ctx.progress(0.3, f"układam {len(sceny)} kadrów")
    storyboard = ctx.llm.structured(pytanie, schema=Storyboard, system=SYSTEM)

    # Model bywa gadatliwy albo skąpy - liczba kadrów ma się zgadzać ze scenami,
    # bo krok trzeci skleja je po numerze z dialogami.
    kadry = list(storyboard.kadry)[: len(sceny)]
    while len(kadry) < len(sceny):
        brakujacy = sceny[len(kadry)]
        kadry.append(type(storyboard.kadry[0])(
            prompt=f"{STYLE.get(styl)}, {bohater}, {brakujacy[0]}, no text",
            proporcje="9:16", dymek="góra",
        ))

    linie = []
    for kadr in kadry:
        linie.append(f"[{kadr.proporcje}][dymek: {kadr.dymek}] {kadr.prompt}")
    tresc = "\n".join(f"{i}. {l}" for i, l in enumerate(linie, start=1))
    ctx.emit("--- storyboard ---\n" + tresc + "\n")
    ctx.progress(1.0, "gotowe")

    return {
        "type": "comic-prompts",
        "title": f"Storyboard: {bohater[:40]}",
        # Treść idzie wprost do apki rysującej i jest parsowana linia po linii.
        "content": tresc,
        "meta": {
            "bohater": bohater,
            "styl": styl,
            "kadrow": len(kadry),
            # Dialogi NIE idą do promptów (model napisałby je w kadrze z błędem),
            # ale krok trzeci ich potrzebuje - wędrują metadanymi.
            "dialogi": "\n".join(
                f"{i}. {d}" for i, (_, d) in enumerate(sceny, start=1) if d
            ) or "(brak)",
            "provider": getattr(ctx.llm, "name", "?"),
        },
    }
