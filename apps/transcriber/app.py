"""Transkryptor - apka wzorcowa typu 'task'.

Zwróć uwagę, czego tu NIE MA: logowania, limitów, zapisu do bazy,
obsługi uploadu, wyboru czy Whisper lokalny czy w chmurze, wątków.
To wszystko robi hub. Tu jest tylko to, co ta apka faktycznie robi.
"""
from __future__ import annotations

from core.srt import from_segments

MANIFEST = {
    "slug": "transcriber",
    "name": "Transkryptor",
    "description": "Zamienia nagranie audio lub wideo na tekst. Możesz nagrać wprost z mikrofonu albo z kamery.",
    "icon": "🎙",
    "tag": "whisper",
    "kind": "task",
    "cost": 1,
    "timeout": 1800,  # Whisper na dużym pliku potrafi mielić długo
    # co apka przyjmuje z innych apek (zasila przycisk "wyślij do...")
    "accepts": ["audio"],
    # jakiego typu artefakt produkuje
    "produces": "transcript",
    # z którego katalogu hub ma pokazać wybór modelu: ta apka liczy
    # Whisperem, więc nie ma po co pokazywać modeli językowych
    "uses": "asr",
    # z tego hub sam generuje formularz - nie piszesz HTML-a
    "inputs": [
        {
            "name": "file",
            "type": "file",
            "label": "Plik audio lub wideo",
            "accept": "audio/*,video/*",
            "required": True,
            # Dokłada przyciski nagrywania z mikrofonu i z kamery. Nagranie
            # ląduje w TYM SAMYM polu, więc apka nie widzi różnicy między
            # nagraniem a plikiem wgranym z dysku.
            "record": True,
        },
        {
            "name": "language",
            "type": "select",
            "label": "Język",
            "options": [
                {"value": "", "label": "wykryj automatycznie"},
                {"value": "pl", "label": "polski"},
                {"value": "en", "label": "angielski"},
                {"value": "de", "label": "niemiecki"},
            ],
            "default": "",
        },
        {
            "name": "format",
            "type": "select",
            "label": "Postać wyniku",
            "options": [
                {"value": "text", "label": "tekst ciągły"},
                {"value": "srt", "label": "napisy .srt (do tłumaczenia i do wideo)"},
            ],
            "default": "text",
        },
    ],
}


def run(ctx, inputs: dict) -> dict:
    """Jedyna funkcja, którą hub wywołuje.

    ctx.asr to Whisper lokalny albo API w chmurze - zależnie od profilu.
    Ta funkcja nie wie który i nie musi wiedzieć.
    """
    path = inputs["file"]  # hub zapisał upload i podał ścieżkę
    language = inputs.get("language") or None
    as_srt = inputs.get("format") == "srt"

    # Wzorzec z postępem: przy długim nagraniu user widzi, że coś się dzieje.
    # Odpowiednik gr.Progress. W notebooku ctx.progress() po prostu drukuje.
    ctx.progress(0.05, "ładuję model")
    ctx.progress(0.15, "transkrybuję nagranie")

    result = ctx.asr.transcribe(path, language=language)

    ctx.progress(1.0, "gotowe")

    meta = {
        "language": result.language,
        "segments": len(result.segments),
        "provider": getattr(ctx.asr, "name", "?"),
    }

    # Napisy to inny typ artefaktu niż transkrypt, więc hub sam podpowie pod
    # wynikiem apkę "Napisy" zamiast copywritera - to ta sama deklaracja
    # `accepts`, tylko rozstrzygnięta w czasie działania.
    if as_srt:
        srt_text = from_segments(result.segments)
        return {
            "type": "subtitles",
            "title": inputs.get("_filename", "Napisy"),
            "content": srt_text,
            "path": ctx.artifacts.store_bytes(".srt", srt_text.encode("utf-8")),
            "meta": meta,
        }

    return {
        "type": "transcript",
        "title": inputs.get("_filename", "Transkrypcja"),
        "content": result.text,
        "meta": meta,
    }
