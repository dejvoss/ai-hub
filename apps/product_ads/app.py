"""Reklama, krok 2: kreacje. Tło od modelu, napisy od programu.

Zdjęcie produktu jest WYMAGANE i to jest różnica wobec kolorowanki, gdzie
zdjęcie bohatera jest opcjonalne. Powód jest rzeczowy: kolorowanka bez zdjęcia
rysuje bohatera z opisu i wychodzi prawidłowa kolorowanka. Reklama bez zdjęcia
rysuje CUDZY produkt - przedmiot, którego nikt nie sprzedaje. To nie jest
gorszy wynik, tylko bezużyteczny.

Tekst nakłada program, nie model - ta sama reguła, co przy dymkach komiksu.
Ma to drugą, przyjemną konsekwencję: **poprawka nagłówka nic nie kosztuje**,
bo to ponowne złożenie warstw, a nie ponowne generowanie tła.
"""
from __future__ import annotations

import io
import zipfile

from PIL import Image

from core.obrazy import pas_tekstu

# Etykieta widoczna w formularzu -> proporcje dla providera obrazów.
FORMATY = {
    "1:1 kwadrat": "1:1",
    "9:16 story": "9:16",
    "16:9 baner": "16:9",
}

MANIFEST = {
    "slug": "product-ads",
    "name": "Reklama: kreacje",
    "description": "Z konceptów i zdjęcia produktu robi gotowe kreacje: tło od "
                   "modelu, nagłówek i CTA dorysowane.",
    "icon": "🖼️",
    "tag": "obrazy",
    "kind": "task",
    "cost": 1,
    "timeout": 1800,
    "accepts": ["ad-concepts"],
    "produces": "images",
    "uses": "images",
    "inputs": [
        {
            "name": "koncepty",
            "type": "textarea",
            "label": "Warianty — jeden na linię: Nagłówek | Tekst | CTA | brief po angielsku",
            "rows": 8,
            "required": True,
            "fill_from_artifact": "content",
        },
        {
            "name": "zdjecie",
            "type": "file",
            "label": "Zdjęcie produktu",
            "accept": "image/*",
            "required": True,
        },
        {
            "name": "formaty",
            "type": "multiselect",
            "label": "Formaty",
            "options": [{"value": k, "label": k} for k in FORMATY],
            "default": ["1:1 kwadrat"],
        },
    ],
}


def parsuj_warianty(tekst: str) -> list[dict]:
    """„Nagłówek | Tekst | CTA | brief" na słowniki.

    Brakujące pola zostają puste zamiast wywracać zadanie: ten tekst jest
    poprawiany ręcznie, a człowiek gubi kreski.
    """
    warianty = []
    for linia in (tekst or "").splitlines():
        linia = linia.strip()
        if not linia or linia.startswith("#"):
            continue
        czesci = [c.strip() for c in linia.split("|")]
        czesci += [""] * (4 - len(czesci))
        if czesci[0] or czesci[3]:
            warianty.append({
                "naglowek": czesci[0], "tekst": czesci[1],
                "cta": czesci[2], "wizual": czesci[3] or czesci[0],
            })
    return warianty


def run(ctx, inputs: dict) -> dict:
    warianty = parsuj_warianty(inputs.get("koncepty"))
    if not warianty:
        raise ValueError(
            "Nie widzę wariantów. Każda linia to jeden, w formacie: "
            "Nagłówek | Tekst | CTA | brief wizualny po angielsku."
        )

    sciezka = inputs.get("zdjecie")
    if not sciezka:
        raise ValueError(
            "Wgraj zdjęcie produktu. Bez niego model narysuje cudzy produkt, "
            "czyli przedmiot, którego nie sprzedajesz."
        )
    produkt = open(sciezka, "rb").read()

    wybrane = [f.strip() for f in (inputs.get("formaty") or "1:1 kwadrat").split(",") if f.strip()]
    proporcje = [FORMATY[f] for f in wybrane if f in FORMATY] or ["1:1"]

    ile = len(warianty) * len(proporcje)
    if ile > 20:
        raise ValueError(f"{ile} kreacji naraz to za dużo - ogranicz warianty albo formaty.")
    ctx.emit(f"wariantów: {len(warianty)} × formatów: {len(proporcje)} = {ile} kreacji\n\n")

    gotowe: list[tuple[str, bytes]] = []
    tla: list[tuple[str, bytes]] = []
    nieudane: list[str] = []
    raport: list[str] = []
    zrobione = 0

    for nr, wariant in enumerate(warianty, start=1):
        for pr in proporcje:
            zrobione += 1
            ctx.progress(zrobione / (ile + 1), f"kreacja {zrobione} z {ile}")
            prompt = wariant["wizual"]
            if "no text" not in prompt.lower():
                # Model poproszony o napis w kadrze napisze go z błędem -
                # a nagłówek i tak nakładamy sami.
                prompt += ", no text"
            ctx.emit(f"{zrobione}/{ile} [{pr}] {prompt[:110]}\n")
            try:
                surowe = ctx.images.generate(prompt, reference=produkt, aspect_ratio=pr)
            except Exception as e:
                nieudane.append(f"wariant {nr} / {pr}: {e}")
                raport.append(f"{nr}. [{pr}] BŁĄD: {e}")
                ctx.emit(f"    -> BŁĄD: {e}\n\n")
                continue

            nazwa = f"wariant-{nr:02d}-{pr.replace(':', 'x')}"
            tla.append((f"{nazwa}-tlo.png", surowe))

            obraz = Image.open(io.BytesIO(surowe)).convert("RGB")
            if wariant["naglowek"]:
                obraz = pas_tekstu(obraz, wariant["naglowek"], "góra")
            if wariant["cta"]:
                obraz = pas_tekstu(obraz, wariant["cta"], "dół")

            buf = io.BytesIO()
            obraz.save(buf, format="PNG")
            gotowe.append((f"{nazwa}.png", buf.getvalue()))
            raport.append(f"{nr}. [{pr}] gotowe — „{wariant['naglowek']}”")
            ctx.emit(f"    -> gotowe, {len(surowe) // 1024} kB\n\n")

    if not gotowe:
        powody = {p.split(": ", 1)[-1] for p in nieudane}
        raise RuntimeError(
            "Nie udało się zrobić ani jednej kreacji. "
            + ("Powód: " + powody.pop() if len(powody) == 1
               else "Szczegóły: " + "; ".join(nieudane[:3]))
        )

    ctx.progress(0.95, "pakuję")
    spakowane = io.BytesIO()
    with zipfile.ZipFile(spakowane, "w", zipfile.ZIP_DEFLATED) as zf:
        for nazwa, dane in gotowe:
            zf.writestr(nazwa, dane)
        # Same tła też, bez napisów: zmiana nagłówka jest wtedy ponownym
        # złożeniem warstw, a nie ponownym generowaniem.
        for nazwa, dane in tla:
            zf.writestr(f"bez-napisow/{nazwa}", dane)

    tresc = "\n".join(raport)
    tresc += "\n\n## Prompty wysłane do modelu\n"
    for nr, w in enumerate(warianty, start=1):
        tresc += f"\n{nr}. `{w['wizual']}`\n"
    if nieudane:
        tresc += "\n\nNie udało się:\n" + "\n".join(nieudane)

    return {
        "type": "images",
        "title": f"Kreacje: {len(gotowe)} szt.",
        "content": tresc,
        "path": ctx.artifacts.store_bytes(".zip", spakowane.getvalue()),
        "meta": {
            "kreacji": len(gotowe),
            "nieudanych": len(nieudane),
            "formaty": ", ".join(wybrane),
            "provider": getattr(ctx.images, "name", "?"),
        },
    }
