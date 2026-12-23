"""Format napisów SRT: składanie i rozkładanie.

W core, bo używają go dwie apki: transkryptor zapisuje w nim wynik, a apka
"Napisy" go czyta, tłumaczy i składa z powrotem. Gdyby każda miała własną
kopię, prędzej czy później rozjechałyby się na milisekundach albo numeracji.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

# "1\n00:00:03,000 --> 00:00:08,120\ntekst" - numer, czasy, tekst do pustej linii
_BLOCK = re.compile(
    r"(\d+)\s*\n"
    r"(\d{2}:\d{2}:\d{2}[,.]\d{3})\s*-->\s*(\d{2}:\d{2}:\d{2}[,.]\d{3})\s*\n"
    r"(.*?)(?=\n\s*\n|\Z)",
    re.S,
)


@dataclass
class Cue:
    index: int
    start: str
    end: str
    text: str


def timestamp(seconds: float) -> str:
    """Sekundy → 'HH:MM:SS,mmm'. Przecinek, nie kropka - tego wymaga SRT."""
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = int(seconds % 60)
    ms = int(round((seconds - int(seconds)) * 1000))
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def from_segments(segments: list[dict]) -> str:
    """Segmenty z Whispera (start/end w sekundach) → tekst SRT."""
    cues = [
        Cue(i, timestamp(seg["start"]), timestamp(seg["end"]), seg["text"].strip())
        for i, seg in enumerate(segments, start=1)
    ]
    return render(cues)


def parse(text: str) -> list[Cue]:
    """Tekst SRT → lista wpisów. Numeruje od nowa, bo pliki z sieci potrafią
    mieć dziury w numeracji, a tłumacz i tak składa plik od zera."""
    cues = []
    for i, m in enumerate(_BLOCK.finditer(text or ""), start=1):
        _, start, end, body = m.groups()
        cues.append(Cue(
            index=i,
            start=start.replace(".", ","),
            end=end.replace(".", ","),
            text=" ".join(line.strip() for line in body.strip().splitlines()),
        ))
    return cues


def render(cues: list[Cue]) -> str:
    return "\n\n".join(
        f"{c.index}\n{c.start} --> {c.end}\n{c.text}" for c in cues
    )
