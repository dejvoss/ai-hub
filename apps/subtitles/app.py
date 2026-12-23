"""Tłumacz - tekst albo napisy .srt, na jeden z ośmiu języków.

Osobna apka, nie zakładka YouTube'a: napisy do filmu, wykładu czy szkolenia
tłumaczy się tak samo jak do materiału na YouTube, a plik .srt bierze się
równie często z dysku, co z transkryptora.

Dwie rzeczy, których nie było w wersji gradiowej:

* **Dzielenie na paczki.** Napisy do pełnometrażowego filmu to grubo ponad
  tysiąc wpisów - jedno żądanie nie zmieściłoby się w oknie kontekstu i cała
  praca przepadałaby przy jednej nieudanej odpowiedzi. Tłumaczymy po
  CHUNK_SIZE wpisów i pokazujemy postęp.
* **Odporność na zgubione wpisy.** Model potrafi oddać paczkę krótszą niż
  dostał. Brakujące wpisy zostają w oryginale zamiast zniknąć z pliku -
  napisy z jedną nieprzetłumaczoną kwestią są użyteczne, z dziurą w czasie nie.
"""
from __future__ import annotations

from pathlib import Path

from apps.subtitles.prompts import system, system_tekst
from apps.subtitles.schema import TranslatedChunk, TranslatedText
from core.srt import Cue, parse, render

# Ile wpisów naraz jedzie do modelu. Za dużo - odpowiedź się urywa,
# za mało - tłumaczenie gubi kontekst zdania ciągnącego się przez kilka wpisów.
CHUNK_SIZE = 40

# Ile znaków zwykłego tekstu naraz. Mniej niż okno kontekstu z zapasem, bo
# model musi jeszcze zmieścić odpowiedź - a ta bywa dłuższa od oryginału.
ZNAKOW_W_PACZCE = 2500

LANGUAGES = [
    {"value": "English", "label": "angielski"},
    {"value": "German", "label": "niemiecki"},
    {"value": "Spanish", "label": "hiszpański"},
    {"value": "French", "label": "francuski"},
    {"value": "Italian", "label": "włoski"},
    {"value": "Ukrainian", "label": "ukraiński"},
    {"value": "Czech", "label": "czeski"},
    {"value": "Polish", "label": "polski"},
]

MANIFEST = {
    # Slug zostaje `subtitles`, choć apka nazywa się teraz inaczej. Po nim idą
    # uprawnienia w bazie i przypisanie starych wyników - zmiana odebrałaby
    # dostęp wszystkim, którzy go mają, i osierociła historię. Slug widać
    # wyłącznie w adresie.
    "slug": "subtitles",
    "name": "Tłumacz",
    "description": "Tłumaczy tekst albo napisy .srt na inny język. Napisy "
                   "rozpoznaje sam i zachowuje znaczniki czasu.",
    "icon": "💬",
    "tag": "llm",
    "kind": "task",
    "cost": 1,
    "timeout": 3600,          # pełnometrażowy film to kilkadziesiąt paczek
    # Przyjmuje wszystko, co jest tekstem: napisy z transkryptora, transkrypt,
    # raport badawczy, tekst copywritera.
    "accepts": ["subtitles", "text", "transcript"],
    # Rzeczywisty typ wyniku zależy od wejścia - napisy zostają napisami,
    # tekst tekstem. To tylko wartość awaryjna.
    "produces": "text",
    "uses": "llm",
    "inputs": [
        {
            "name": "file",
            "type": "file",
            "label": "Plik .srt albo .txt (albo wklej treść niżej)",
            "accept": ".srt,.txt,.md,text/plain",
            "required": False,
        },
        {
            "name": "srt",
            "type": "textarea",
            "label": "Tekst do przetłumaczenia albo treść napisów",
            "rows": 10,
            "required": False,
            "fill_from_artifact": "content",
        },
        {
            "name": "language",
            "type": "select",
            "label": "Przetłumacz na",
            "options": LANGUAGES,
            "default": "English",
        },
    ],
}


def _read_input(inputs: dict) -> str:
    path = inputs.get("file")
    if path:
        # Napisy z sieci bywają w cp1250 albo latin-2; nieznany znak nie może
        # wywalić całego zadania, więc czytamy z podmianą.
        return Path(path).read_text(encoding="utf-8", errors="replace")
    return (inputs.get("srt") or "").strip()


def _translate_chunk(ctx, chunk: list[Cue], language: str) -> list[Cue]:
    """Tłumaczy jedną paczkę. Wpis, którego model nie oddał, zostaje po staremu."""
    payload = render(chunk)
    result = ctx.llm.structured(payload, schema=TranslatedChunk, system=system(language))

    translated = {c.index: c.text.strip() for c in result.cues if c.text.strip()}
    return [
        Cue(index=c.index, start=c.start, end=c.end, text=translated.get(c.index, c.text))
        for c in chunk
    ]


def _paczki_tekstu(tekst: str) -> list[str]:
    """Dzieli tekst na paczki, łamiąc na akapitach.

    Łamanie w środku zdania psuje tłumaczenie na styku paczek - model nie
    widzi końca myśli i zaczyna ją od nowa. Pusta linia jest naturalną granicą
    i przy okazji zostaje zachowana w wyniku.
    """
    paczki, biezaca = [], ""
    for akapit in tekst.split("\n\n"):
        if biezaca and len(biezaca) + len(akapit) > ZNAKOW_W_PACZCE:
            paczki.append(biezaca)
            biezaca = akapit
        else:
            biezaca = f"{biezaca}\n\n{akapit}" if biezaca else akapit
    if biezaca:
        paczki.append(biezaca)
    return paczki or [tekst]


def _tlumacz_tekst(ctx, tekst: str, language: str, label: str) -> dict:
    paczki = _paczki_tekstu(tekst)
    ctx.emit(f"zwykły tekst, {len(tekst)} znaków w {len(paczki)} paczkach -> {label}\n\n")

    wynik = []
    for i, paczka in enumerate(paczki):
        ctx.progress(i / len(paczki), f"tłumaczę {i + 1} z {len(paczki)}")
        przetlumaczona = ctx.llm.structured(
            paczka, schema=TranslatedText, system=system_tekst(language)
        ).tekst
        ctx.emit(przetlumaczona + "\n\n")
        wynik.append(przetlumaczona)

    tresc = "\n\n".join(wynik)
    return {
        "type": "text",
        "title": f"Tłumaczenie ({label})",
        "content": tresc,
        "path": ctx.artifacts.store_bytes(".txt", tresc.encode("utf-8")),
        "meta": {
            "jezyk": label,
            "paczek": len(paczki),
            "znakow_wejscia": len(tekst),
            "znakow_wyjscia": len(tresc),
            "provider": getattr(ctx.llm, "name", "?"),
        },
    }


def run(ctx, inputs: dict) -> dict:
    language = inputs.get("language") or "English"
    label = next((l["label"] for l in LANGUAGES if l["value"] == language), language)
    wejscie = _read_input(inputs)
    if not wejscie.strip():
        raise ValueError("Wklej tekst albo wgraj plik do przetłumaczenia.")

    # Rozpoznajemy po treści, nie po rozszerzeniu ani po polu w formularzu:
    # napisy równie często wkleja się do pola tekstowego, co wgrywa jako plik,
    # a pytanie użytkownika "co to jest" byłoby pytaniem o coś, co widać.
    cues = parse(wejscie)
    if not cues:
        return _tlumacz_tekst(ctx, wejscie, language, label)

    ctx.emit(f"napisy: {len(cues)} wpisów -> {label}\n\n")
    chunks = [cues[i : i + CHUNK_SIZE] for i in range(0, len(cues), CHUNK_SIZE)]
    out: list[Cue] = []
    nieprzetlumaczone = 0

    for i, chunk in enumerate(chunks):
        ctx.progress(i / len(chunks), f"tłumaczę {i + 1} z {len(chunks)}")
        done = _translate_chunk(ctx, chunk, language)
        nieprzetlumaczone += sum(1 for a, b in zip(chunk, done) if a.text == b.text)
        ctx.emit("\n".join(c.text for c in done) + "\n")
        out.extend(done)

    ctx.progress(1.0, "składam plik")
    srt_text = render(out)

    return {
        "type": "subtitles",
        "title": f"Napisy ({label})",
        "content": srt_text,
        # plik do pobrania - napisy wgrywa się do odtwarzacza, nie kopiuje z ekranu
        "path": ctx.artifacts.store_bytes(".srt", srt_text.encode("utf-8")),
        "meta": {
            "jezyk": label,
            "wpisow": len(out),
            "paczek": len(chunks),
            "bez_tlumaczenia": nieprzetlumaczone,
            "provider": getattr(ctx.llm, "name", "?"),
        },
    }
