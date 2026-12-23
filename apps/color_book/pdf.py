"""Składanie stron w album A4 gotowy do druku.

Rysowanie tekstu i sam PDF przeniosły się do `core/obrazy.py` przy drugim
realnym użyciu (dymki komiksu). Tu zostaje cienka warstwa zgodności, żeby
apka wołała dalej to, co wołała - i żeby było widać, gdzie to teraz mieszka.
"""
from __future__ import annotations

from io import BytesIO

from PIL import Image

from core.obrazy import A4, do_pdf, tytul_na_gorze  # noqa: F401  (A4 używa test)


def with_title(image_bytes: bytes, title: str) -> Image.Image:
    return tytul_na_gorze(Image.open(BytesIO(image_bytes)).convert("RGB"), title)


def to_pdf(images: list[Image.Image]) -> bytes:
    return do_pdf(images, szare=True)
