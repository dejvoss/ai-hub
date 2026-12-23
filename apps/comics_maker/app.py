"""Komiks, krok 3: panele, dymki, PDF i klatki dla montażu.

Oddaje DWIE rzeczy naraz, bo służą dwóm różnym odbiorcom: PDF ogląda
i akceptuje człowiek (nadaje się też do druku), a pojedyncze PNG-i są tym,
z czego n8n składa reela. Stąd ZIP - `ctx.artifacts.store_bytes()` zapisuje
jeden plik, a tu plików jest kilkanaście.

Dwie decyzje, które przenikają całą apkę:

* **Panel po panelu, nigdy cała strona naraz.** Model poproszony o stronę
  z czterema kadrami zwraca cztery kadry zespawane w jeden obrazek - nie da
  się wtedy ani powtórzyć jednego nieudanego, ani wstawić dymka w konkretne
  miejsce, ani policzyć kosztu.
* **Dymki rysuje Pillow, nie model.** Prompt kończy się `no text`, a kwestię
  wkładamy sami, na półprzezroczystym pasie. Modele piszą tekst źle, a dymek
  z literówką psuje panel, za który już zapłacono.
"""
from __future__ import annotations

import io
import re
import zipfile

from PIL import Image

from core.obrazy import do_pdf, pas_tekstu, plansza

MANIFEST = {
    "slug": "comics-maker",
    "name": "Komiks: panele i PDF",
    "description": "Ze storyboardu rysuje panele, dorysowuje dymki i oddaje "
                   "PDF do przeglądu oraz PNG-i do montażu reela.",
    "icon": "💥",
    "tag": "obrazy",
    "kind": "task",
    "cost": 1,
    "timeout": 1800,  # panel po ~minucie, odcinek to kilka paneli
    "accepts": ["comic-prompts"],
    "produces": "comic-pages",
    "uses": "images",
    "inputs": [
        {
            "name": "prompty",
            "type": "textarea",
            "label": "Storyboard — jedna linia na kadr, z apki „Komiks: reżyser”",
            "rows": 12,
            "required": True,
            "fill_from_artifact": "content",
        },
        {
            "name": "dialogi",
            "type": "textarea",
            "label": "Dialogi — „N. POSTAĆ: kwestia”. Puste = panele bez dymków.",
            "rows": 6,
            "required": False,
            "fill_from_artifact": "meta.dialogi",
        },
        {
            "name": "marka",
            "type": "text",
            "label": "Marka na planszę końcową",
            "required": False,
            "fill_from_artifact": "meta.marka",
        },
        {
            # Bohater komiksowy jest rysunkowy, więc zdjęcia zwykle nie ma.
            # Zamiast niego można podać panel z poprzedniego odcinka.
            "name": "referencja",
            "type": "file",
            "label": "Wygląd bohatera (opcjonalnie — np. panel z poprzedniego odcinka)",
            "accept": "image/*",
            "required": False,
        },
    ],
}

WIERSZ = re.compile(
    r"^\s*(\d+)[.)]\s*(?:\[\s*([0-9]+:[0-9]+)\s*\])?\s*(?:\[\s*dymek:\s*([^\]]*)\])?\s*(.+)$"
)


def parsuj_storyboard(tekst: str) -> list[dict]:
    """„N. [9:16][dymek: góra] prompt" → lista kadrów.

    Brak nawiasów nie jest błędem: człowiek poprawia ten tekst ręcznie i ma
    prawo dopisać linię bez ozdobników. Wtedy idą wartości domyślne - reel
    jest pionowy, dymek u góry.
    """
    kadry = []
    for linia in (tekst or "").splitlines():
        m = WIERSZ.match(linia)
        if not m:
            continue
        kadry.append({
            "numer": int(m.group(1)),
            "proporcje": m.group(2) or "9:16",
            "dymek": (m.group(3) or "góra").strip(),
            "prompt": m.group(4).strip(),
        })
    return kadry


def parsuj_dialogi(tekst: str) -> dict[int, str]:
    dialogi = {}
    for linia in (tekst or "").splitlines():
        m = re.match(r"^\s*(\d+)[.)]\s*(.+)$", linia)
        if m and m.group(2).strip() and m.group(2).strip() != "(brak)":
            dialogi[int(m.group(1))] = m.group(2).strip()
    return dialogi


def run(ctx, inputs: dict) -> dict:
    kadry = parsuj_storyboard(inputs.get("prompty"))
    if not kadry:
        raise ValueError(
            "Nie widzę kadrów. Każda linia to jeden kadr, w formacie: "
            "1. [9:16][dymek: góra] opis kadru po angielsku."
        )
    if len(kadry) > 24:
        raise ValueError("Ponad 24 kadry naraz - podziel na odcinki.")

    dialogi = parsuj_dialogi(inputs.get("dialogi"))
    marka = (inputs.get("marka") or "").strip()
    sciezka = inputs.get("referencja")
    referencja = open(sciezka, "rb").read() if sciezka else None

    ctx.emit(f"kadrów: {len(kadry)} | dymków: {len(dialogi)} | "
             f"referencja: {'tak' if referencja else 'nie'}\n\n")

    panele: list[Image.Image] = []
    klatki: list[tuple[str, bytes]] = []
    nieudane: list[str] = []
    raport: list[str] = []

    for i, kadr in enumerate(kadry, start=1):
        ctx.progress(i / (len(kadry) + 1), f"rysuję kadr {i} z {len(kadry)}")
        ctx.emit(f"{i}/{len(kadry)} [{kadr['proporcje']}] {kadr['prompt'][:120]}\n")
        try:
            surowy = ctx.images.generate(
                kadr["prompt"], reference=referencja, aspect_ratio=kadr["proporcje"]
            )
        except Exception as e:
            # Jeden odrzucony kadr nie może zabrać pozostałych, które już
            # kosztowały. Zapisujemy treść błędu, nie nazwę klasy.
            nieudane.append(f"kadr {i}: {e}")
            raport.append(f"{i}. BŁĄD: {e}")
            ctx.emit(f"    -> BŁĄD: {e}\n\n")
            continue

        obraz = Image.open(io.BytesIO(surowy)).convert("RGB")
        if referencja is None:
            # Pierwszy udany panel zostaje wzorcem dla następnych: bohater
            # komiksowy jest rysunkowy, więc zdjęcia zwykle nie ma, a model
            # obrazowy nie pamięta poprzedniego wywołania.
            referencja = surowy
            ctx.emit("    -> ten panel został wzorcem wyglądu dla kolejnych\n")

        if dialogi.get(kadr["numer"]):
            obraz = pas_tekstu(obraz, dialogi[kadr["numer"]], kadr["dymek"])

        panele.append(obraz)
        buf = io.BytesIO()
        obraz.save(buf, format="PNG")
        klatki.append((f"kadr-{i:02d}.png", buf.getvalue()))
        raport.append(f"{i}. gotowe, {len(surowy) // 1024} kB"
                      + (f" + dymek ({kadr['dymek']})" if dialogi.get(kadr["numer"]) else ""))
        ctx.emit(f"    -> gotowe, {len(surowy) // 1024} kB\n\n")

    if not panele:
        powody = {p.split(": ", 1)[-1] for p in nieudane}
        raise RuntimeError(
            "Nie udało się narysować ani jednego kadru. "
            + ("Powód: " + powody.pop() if len(powody) == 1
               else "Szczegóły: " + "; ".join(nieudane[:3]))
        )

    if marka:
        # Marka pojawia się TYLKO tutaj. W kadrach jej nie ma świadomie:
        # odcinek kończący się „i wtedy zadzwonił do nas" jest reklamą.
        koncowa = plansza(marka, panele[-1].size, podpis="")
        panele.append(koncowa)
        buf = io.BytesIO()
        koncowa.save(buf, format="PNG")
        klatki.append(("kadr-99-marka.png", buf.getvalue()))

    ctx.progress(0.95, "składam PDF i paczkę")
    pdf = do_pdf(panele, szare=False)

    spakowane = io.BytesIO()
    with zipfile.ZipFile(spakowane, "w", zipfile.ZIP_DEFLATED) as zf:
        for nazwa, dane in klatki:
            zf.writestr(nazwa, dane)
        zf.writestr("odcinek.pdf", pdf)

    tresc = "\n".join(raport)
    tresc += "\n\n## Prompty wysłane do modelu\n"
    for kadr in kadry:
        tresc += f"\n{kadr['numer']}. [{kadr['proporcje']}] `{kadr['prompt']}`\n"
    if nieudane:
        tresc += "\n\nNie udało się narysować:\n" + "\n".join(nieudane)

    return {
        "type": "comic-pages",
        "title": f"Komiks: {len(panele)} kadrów",
        "content": tresc,
        "path": ctx.artifacts.store_bytes(".zip", spakowane.getvalue()),
        "meta": {
            "kadrow": len(panele),
            "nieudanych": len(nieudane),
            "dymkow": sum(1 for k in kadry if dialogi.get(k["numer"])),
            "marka": marka or "(brak planszy końcowej)",
            "provider": getattr(ctx.images, "name", "?"),
        },
    }
