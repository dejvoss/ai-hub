"""Reklama, krok 1: koncepty. Tanio i bez obrazków.

Dlaczego osobno od rysowania: warianty istnieją po to, żeby WYBRAĆ jeden.
Wyrenderowanie pięciu kreacji, z których cztery idą do kosza, to płacenie
za decyzję, którą i tak podejmuje człowiek patrząc na tekst.

Dlaczego to nie jest copywriter: copywriter pisze tekst dla człowieka do
przeczytania. Ta apka pisze brief dla DRUGIEJ MASZYNY - pole `wizual` jest
instrukcją dla modelu obrazowego, po angielsku, o kadrze i świetle, a nie
o zaletach produktu.
"""
from __future__ import annotations

from apps.ad_concepts.prompts import SYSTEM, TONY, build
from apps.ad_concepts.schema import Koncepty
from core.profil_firmy import wczytaj

MANIFEST = {
    "slug": "ad-concepts",
    "name": "Reklama: koncepty",
    "description": "Z profilu firmy robi warianty reklamy: nagłówek, tekst, CTA "
                   "i brief wizualny. Nic nie rysuje.",
    "icon": "💡",
    "tag": "llm",
    "kind": "task",
    "cost": 1,
    "accepts": ["company-profile", "text"],
    "produces": "ad-concepts",
    "uses": "llm",
    "inputs": [
        {
            "name": "profil",
            "type": "textarea",
            "label": "Profil firmy albo opis produktu — osiem pól z apki „Profil firmy” "
                     "albo zwykły tekst",
            "rows": 8,
            "required": True,
            "fill_from_artifact": "content",
        },
        {
            "name": "odbiorca",
            "type": "text",
            "label": "Do kogo mówimy (np. rodzice dzieci 3-6 lat)",
            "required": False,
        },
        {
            "name": "ton",
            "type": "select",
            "label": "Ton",
            "options": [{"value": t, "label": t} for t in TONY],
            "default": "rzeczowy",
        },
        {
            "name": "wariantow",
            "type": "select",
            "label": "Ile wariantów",
            "options": [{"value": str(n), "label": str(n)} for n in (3, 5)],
            "default": "3",
        },
    ],
}


def run(ctx, inputs: dict) -> dict:
    surowy = (inputs.get("profil") or "").strip()
    if not surowy:
        raise ValueError("Wklej profil firmy albo opis produktu.")

    # Ten sam tekst obsługuje dwa wejścia: artefakt `company-profile` (osiem
    # pól) i zwykły opis wklejony z palca. Rozróżniamy je PO TREŚCI, nie
    # dodatkowym polem w formularzu - pytanie „co to jest" byłoby pytaniem
    # o coś, co widać.
    pola = wczytaj(surowy)
    wlasny = "" if any(pola.values()) else surowy

    try:
        ile = max(3, min(5, int(inputs.get("wariantow") or 3)))
    except ValueError:
        ile = 3
    ton = inputs.get("ton") or "rzeczowy"

    pytanie = build(pola, (inputs.get("odbiorca") or "").strip(), ton, ile, wlasny)
    ctx.emit(f"--- instrukcja ---\n{SYSTEM.strip()}\n")
    ctx.emit(f"\n--- zlecenie ---\n{pytanie}\n\n")

    ctx.progress(0.3, f"układam {ile} wariantów")
    wynik = ctx.llm.structured(pytanie, schema=Koncepty, system=SYSTEM)
    warianty = list(wynik.warianty)[:ile]
    if not warianty:
        raise RuntimeError("Model nie zwrócił ani jednego wariantu.")

    # Treść idzie wprost do apki rysującej i jest parsowana linia po linii:
    # cztery pola rozdzielone kreską, ten sam kształt co sceny kolorowanki.
    linie = [f"{w.naglowek} | {w.tekst} | {w.cta} | {w.wizual}" for w in warianty]
    tresc = "\n".join(linie)
    ctx.emit("--- warianty ---\n" + tresc + "\n")
    ctx.progress(1.0, "gotowe")

    dlugie = [w.naglowek for w in warianty if len(w.naglowek) > 40]
    return {
        "type": "ad-concepts",
        "title": f"Koncepty: {warianty[0].naglowek[:40]}",
        "content": tresc,
        "meta": {
            "wariantow": len(warianty),
            "ton": ton,
            "czego_nie_wolno": pola.get("czego_nie_wolno") or "(nie podano)",
            # Program zawija tekst, więc długi nagłówek jest brzydki, a nie
            # niemożliwy - mówimy o tym zamiast go po cichu ucinać.
            "za_dlugie_naglowki": ", ".join(dlugie) or "brak",
            "provider": getattr(ctx.llm, "name", "?"),
        },
    }
