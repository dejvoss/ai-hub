"""Generowanie obrazów. Trzeci rodzaj providera, obok LLM i ASR.

Apka mówi "narysuj to" i dostaje bajty PNG. Nie wie, czy provider oddał
obrazek linkiem do CDN-u, czy base64 w odpowiedzi, ani czy w ogóle poszło
żądanie do sieci - w profilu demo rysuje atrapa.
"""
from __future__ import annotations

import base64
import os
from io import BytesIO
from typing import Protocol

import httpx

from core.providers.base import limit_czasu


class ImageProvider(Protocol):
    name: str

    def generate(self, prompt: str, *, reference: bytes | None = None, **kw) -> bytes:
        """Zwraca gotowy obrazek jako bajty PNG."""
        ...


class AimlImages:
    """AI/ML API - modele obrazowe z referencją (image-to-image).

    Referencja to zdjęcie, którego bohater ma zostać zachowany na wszystkich
    stronach kolorowanki. Idzie w żądaniu jako data URI, bo endpoint przyjmuje
    listę `image_urls`, a nie upload pliku.
    """

    name = "aiml_images"

    def __init__(self, cfg: dict):
        self.base_url = cfg.get("base_url", "https://ai.aimlapi.com/v1").rstrip("/")
        self.model = cfg.get("model", "google/gemini-3.1-flash-image-preview")
        self.api_key_env = cfg.get("api_key_env", "AIMLAPI_KEY")
        self.api_key = os.getenv(self.api_key_env, "")
        # Parametry jakości siedzą w config.yaml, żeby dało się je pokręcić
        # bez dotykania kodu - to one decydują, jak wiernie trzymany jest
        # bohater z referencji.
        self.aspect_ratio = cfg.get("aspect_ratio", "3:4")
        self.resolution = cfg.get("resolution", "2K")
        self.guidance_scale = cfg.get("guidance_scale", 20)
        self.image_fidelity = cfg.get("image_fidelity", 0.7)
        self.timeout = limit_czasu(int(cfg.get("timeout", 180)))

    def generate(self, prompt: str, *, reference: bytes | None = None, **kw) -> bytes:
        if not self.api_key:
            raise RuntimeError(f"Brak klucza API - ustaw {self.api_key_env} w pliku .env")

        body = {
            "model": kw.get("model", self.model),
            "prompt": prompt,
            # Proporcje per WYWOŁANIE, z `config.yaml` jako wartością domyślną.
            # Przez długi czas dało się je ustawić tylko w konfiguracji, czyli
            # raz na profil - a jedna apka potrzebuje w jednym przebiegu kilku:
            # panel komiksu jest pionowy jak reel (9:16), plansza otwierająca
            # bywa pozioma, a zestaw reklam ma trzy formaty naraz.
            "aspect_ratio": kw.get("aspect_ratio") or self.aspect_ratio,
            "resolution": self.resolution,
            "guidance_scale": self.guidance_scale,
            "image_fidelity": self.image_fidelity,
            "output_mime_type": "png",
        }
        if reference:
            b64 = base64.b64encode(reference).decode("ascii")
            body["image_urls"] = [f"data:image/png;base64,{b64}"]

        r = httpx.post(
            f"{self.base_url}/images/generations",
            headers={"Authorization": f"Bearer {self.api_key}"},
            json=body,
            timeout=self.timeout,
        )
        r.raise_for_status()
        data = r.json()["data"][0]

        # Dwa kształty odpowiedzi w zależności od modelu. Apka ma dostać
        # jedno i to samo, więc różnicę zjadamy tutaj.
        if data.get("b64_json"):
            return base64.b64decode(data["b64_json"])
        img = httpx.get(data["url"], timeout=self.timeout, follow_redirects=True)
        img.raise_for_status()
        return img.content


class DummyImages:
    """Atrapa dla profilu demo - rysuje kartkę z tekstem promptu.

    Dzięki temu cały przepływ kolorowanki (sceny → obrazki → PDF) da się
    przeklikać bez klucza i bez wydawania ani grosza.
    """

    name = "dummy_images"

    # Najdłuższy bok atrapy. Reszta wynika z proporcji - atrapa rysująca
    # zawsze 3:4 kłamałaby o układzie strony i album ze stron pionowych
    # wyglądałby w demo inaczej niż naprawdę.
    DLUZSZY_BOK = 1365

    def __init__(self, cfg: dict | None = None):
        self.aspect_ratio = (cfg or {}).get("aspect_ratio", "3:4")

    def _wymiary(self, proporcje: str) -> tuple[int, int]:
        try:
            szer, wys = (int(x) for x in proporcje.split(":", 1))
            if szer <= 0 or wys <= 0:
                raise ValueError
        except Exception:
            szer, wys = 3, 4
        if szer >= wys:
            return self.DLUZSZY_BOK, max(1, round(self.DLUZSZY_BOK * wys / szer))
        return max(1, round(self.DLUZSZY_BOK * szer / wys)), self.DLUZSZY_BOK

    def generate(self, prompt: str, *, reference: bytes | None = None, **kw) -> bytes:
        from PIL import Image, ImageDraw

        rozmiar = self._wymiary(kw.get("aspect_ratio") or self.aspect_ratio)
        img = Image.new("RGB", rozmiar, "white")
        draw = ImageDraw.Draw(img)
        draw.rectangle([40, 40, rozmiar[0] - 40, rozmiar[1] - 40], outline="black", width=6)
        draw.text((80, 120), "ATRAPA OBRAZKA (profil demo)", fill="black")
        for i in range(0, len(prompt[:400]), 60):
            draw.text((80, 180 + i * 4 // 3), prompt[i : i + 60], fill="black")

        buf = BytesIO()
        img.save(buf, format="PNG")
        return buf.getvalue()


IMAGE_REGISTRY: dict[str, type] = {
    "aiml_images": AimlImages,
    "dummy_images": DummyImages,
}
