"""Kolorowanka, krok 2: ze scen robi album PDF do druku.

Wejściem jest lista scen z apki "Kolorowanka: sceny" - wstawiona do pola
tekstowego, więc możesz ją przed uruchomieniem poprawić, skrócić albo napisać
od zera. Drugim wejściem jest zdjęcie referencyjne: to z niego model bierze
wygląd bohatera, dzięki czemu ten sam pies wraca na każdej stronie.

Jedna scena, której model nie narysuje, nie przerywa całości - wypada z albumu
i ląduje w szczegółach wyniku. Zadanie trwa kilka minut, więc przerwanie go
po ostatniej stronie byłoby najgorszym możliwym momentem na błąd.
"""
from __future__ import annotations

from pathlib import Path

from apps.color_book.pdf import to_pdf, with_title

# Styl jest stały: to on decyduje, że wychodzi kolorowanka, a nie ilustracja.
STYLE = (
    "High-quality coloring book page, clean black and white line art, "
    "bold outlines, white background, no shading, no gradients."
)
# Bohater trafia do promptu na jeden z dwóch sposobów. Ze zdjęciem model
# trzyma się WYGLĄDU z fotografii i ten sam pies wraca na każdej stronie -
# to jest najlepszy wariant i po to zdjęcie istnieje. Bez zdjęcia zostaje
# opis słowny: postać jest wtedy spójna tylko tyle, ile wynika z opisu.
REFERENCE = "The specific character from the reference image with its unique features"
DOMYSLNY_BOHATER = "Zora, pies"


def _bohater_do_promptu(hero: str, ze_zdjeciem: bool) -> str:
    if ze_zdjeciem:
        return REFERENCE
    return f"The main character ({hero}), drawn consistently on every page,"

MANIFEST = {
    "slug": "color-book",
    "name": "Kolorowanka: album PDF",
    "description": "Ze scen robi kolorowankę w PDF do druku. Zdjęcie bohatera "
                   "nieobowiązkowe - poprawia spójność postaci.",
    "icon": "🎨",
    "tag": "obrazy",
    "kind": "task",
    "cost": 1,
    "timeout": 1800,          # kilka stron po ~minucie każda
    "accepts": ["scenes"],
    "produces": "pdf",
    # rysuje, nie pisze - wyboru modelu językowego tu nie ma po co pokazywać
    "uses": "images",
    "inputs": [
        {
            "name": "scenes",
            "type": "textarea",
            "label": "Sceny - jedna na linię, w formacie: Tytuł | opis sceny po angielsku",
            "rows": 10,
            "required": True,
            "fill_from_artifact": "content",
        },
        {
            # Ta sama nazwa i ta sama wartość domyślna co w apce od scen -
            # to jest jeden i ten sam bohater, więc nie ma powodu, żeby raz
            # trzeba go było podawać, a raz nie. Przy przekazaniu artefaktu
            # pole wypełnia się samo, wartością użytą przy układaniu scen.
            "name": "hero",
            "type": "text",
            "label": "Bohater (imię i krótki opis)",
            "default": DOMYSLNY_BOHATER,
            "fill_from_artifact": "meta.bohater",
        },
        {
            "name": "reference",
            "type": "file",
            "label": "Zdjęcie bohatera (PNG lub JPG)",
            "accept": "image/*",
            "required": False,
        },
    ],
}


def parse_scenes(text: str) -> list[tuple[str, str]]:
    """'Tytuł | opis' na linię. Linia bez kreski to sam opis, bez tytułu."""
    out = []
    for line in (text or "").splitlines():
        line = line.strip()
        if not line:
            continue
        title, _, action = line.partition("|")
        if action.strip():
            out.append((title.strip(), action.strip()))
        else:
            out.append(("", title.strip()))
    return out


def run(ctx, inputs: dict) -> dict:
    scenes = parse_scenes(inputs.get("scenes"))
    if not scenes:
        raise ValueError(
            "Brak scen. Każda linia to jedna strona, w formacie: Tytuł | opis sceny."
        )
    if len(scenes) > 20:
        raise ValueError("Maksymalnie 20 stron na album - podziel materiał na części.")

    hero = (inputs.get("hero") or DOMYSLNY_BOHATER).strip()
    sciezka = inputs.get("reference")
    reference = Path(sciezka).read_bytes() if sciezka else None
    bohater = _bohater_do_promptu(hero, reference is not None)

    # Podgląd na żywo. Rysowanie trwa minutami i bez tego jedyną informacją
    # jest pasek postępu - a przy dopracowywaniu promptu chce się widzieć,
    # o CO dokładnie hub prosi model, nie tylko że o coś prosi.
    ctx.emit(f"bohater: {bohater}\n")
    ctx.emit(f"styl: {STYLE}\n")
    ctx.emit(f"zdjęcie referencyjne: {'tak' if reference else 'nie'}\n\n")

    strony = []
    nieudane = []
    prompty: list[tuple[str, str, str]] = []
    for i, (title, action) in enumerate(scenes):
        ctx.progress(i / len(scenes), f"rysuję {i + 1} z {len(scenes)}: {title or action[:30]}")
        prompt = (
            f"{STYLE} {bohater} is {action}. "
            "Minimalist vector style, perfect for printing and coloring."
        )
        ctx.emit(f"{i + 1}/{len(scenes)} {title or '(bez tytułu)'}\n    {prompt}\n")
        try:
            raw = ctx.images.generate(prompt, reference=reference)
        except Exception as e:
            # Świadomie łapiemy wszystko: jedna odrzucona scena nie może
            # zabrać pozostałych, które już kosztowały. Zapisujemy treść
            # błędu, nie nazwę klasy - "RuntimeError" nie mówi nikomu nic,
            # a "Brak klucza API" mówi wszystko.
            nieudane.append(f"{title or action[:40]}: {e}")
            prompty.append((title, prompt, f"BŁĄD: {e}"))
            ctx.emit(f"    -> BŁĄD: {e}\n\n")
            continue
        strony.append(with_title(raw, title))
        prompty.append((title, prompt, f"gotowe, {len(raw) // 1024} kB"))
        ctx.emit(f"    -> gotowe, {len(raw) // 1024} kB\n\n")

    if not strony:
        # Gdy wszystkie sceny padły z tego samego powodu (najczęściej: brak
        # klucza), powtarzanie go przy każdej z nich tylko zaciemnia.
        powody = {p.split(": ", 1)[-1] for p in nieudane}
        raise RuntimeError(
            "Nie udało się wygenerować ani jednej strony. "
            + ("Powód: " + powody.pop() if len(powody) == 1
               else "Szczegóły: " + "; ".join(nieudane[:3]))
        )

    ctx.progress(0.95, "składam PDF")
    pdf = to_pdf(strony)

    podsumowanie = "\n".join(
        f"{i}. {title or '(bez tytułu)'}" for i, (title, _) in enumerate(scenes, start=1)
    )
    if reference is None:
        podsumowanie += ("\n\nBez zdjęcia referencyjnego — postać narysowana z opisu "
                         f"„{hero}”. Wgraj zdjęcie, żeby bohater był ten sam na "
                         "każdej stronie.")

    # Prompty zostają w wyniku, nie tylko w oknie postępu: przy dopracowywaniu
    # stylu wraca się do nich po godzinach, a okno postępu znika razem
    # z zadaniem. To jest ta sama informacja, którą wyszukiwarka źródeł
    # wypisuje jako listę użytych zapytań.
    podsumowanie += "\n\n## Prompty wysłane do modelu\n"
    podsumowanie += f"\nBohater w prompcie: `{bohater}`\n"
    podsumowanie += f"\nStyl: `{STYLE}`\n"
    for i, (title, prompt, stan) in enumerate(prompty, start=1):
        podsumowanie += f"\n{i}. **{title or '(bez tytułu)'}** — {stan}\n   `{prompt}`\n"
    if nieudane:
        podsumowanie += "\n\nNie udało się narysować:\n" + "\n".join(nieudane)

    return {
        "type": "pdf",
        "title": "Kolorowanka",
        "content": podsumowanie,
        "path": ctx.artifacts.store_bytes(".pdf", pdf),
        "meta": {
            "bohater": hero,
            "ze_zdjeciem": reference is not None,
            "stron": len(strony),
            "nieudanych": len(nieudane),
            "provider": getattr(ctx.images, "name", "?"),
        },
    }
