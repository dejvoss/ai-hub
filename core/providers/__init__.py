"""Fabryka providerów - czyta profil z configu i zwraca gotowe obiekty.

Jeśli wybrany provider nie jest dostępny (brak klucza, brak Ollamy),
schodzimy na atrapę zamiast wywalać całą aplikację. Dzięki temu szkielet
uruchamia się u Ciebie od razu, zanim cokolwiek skonfigurujesz.
"""
from __future__ import annotations

import logging

from core.config import get_settings
from core.providers.asr import ASR_REGISTRY, DummyASR
from core.providers.base import ASRProvider, LLMProvider, Transcript
from core.providers.images import IMAGE_REGISTRY, DummyImages, ImageProvider
from core.providers.llm import LLM_REGISTRY, EchoLLM
from core.providers.search import (SEARCH_REGISTRY, DummySearch, SearchHit,
                                   SearchProvider)

log = logging.getLogger(__name__)

__all__ = ["get_llm", "get_asr", "get_images", "get_search", "opis_providerow",
           "LLMProvider", "ASRProvider", "ImageProvider", "SearchProvider",
           "Transcript", "SearchHit"]

_cache: dict[str, object] = {}


def get_llm(name: str | None = None) -> LLMProvider:
    settings = get_settings()
    name = name or settings.llm_name
    if name not in _cache:
        cls = LLM_REGISTRY.get(name)
        if cls is None:
            log.warning("Nieznany provider LLM '%s' - używam atrapy", name)
            cls = EchoLLM
        _cache[name] = cls(settings.provider_config(name))
    return _cache[name]  # type: ignore[return-value]


def get_asr(name: str | None = None) -> ASRProvider:
    settings = get_settings()
    name = name or settings.asr_name
    key = f"asr:{name}"
    if key not in _cache:
        cls = ASR_REGISTRY.get(name)
        if cls is None:
            log.warning("Nieznany provider ASR '%s' - używam atrapy", name)
            cls = DummyASR
        _cache[key] = cls(settings.provider_config(name))
    return _cache[key]  # type: ignore[return-value]


def get_images(name: str | None = None) -> ImageProvider:
    settings = get_settings()
    name = name or settings.images_name
    key = f"img:{name}"
    if key not in _cache:
        cls = IMAGE_REGISTRY.get(name)
        if cls is None:
            log.warning("Nieznany provider obrazów '%s' - używam atrapy", name)
            cls = DummyImages
        _cache[key] = cls(settings.provider_config(name))
    return _cache[key]  # type: ignore[return-value]


def get_search(name: str | None = None) -> SearchProvider:
    settings = get_settings()
    name = name or settings.search_name
    key = f"search:{name}"
    if key not in _cache:
        cls = SEARCH_REGISTRY.get(name)
        if cls is None:
            log.warning("Nieznany provider wyszukiwania '%s' - używam atrapy", name)
            cls = DummySearch
        _cache[key] = cls(settings.provider_config(name))
    return _cache[key]  # type: ignore[return-value]


def opis_providerow() -> str:
    """Jedna linia do logu startowego: kto liczy i czy ma czym.

    Wypisujemy WSZYSTKIE cztery rodzaje, nie wybrane dwa - inaczej dołożenie
    providera cicho wypada z logu i przy diagnozie wygląda, jakby go nie było.

    Brak klucza sygnalizujemy od razu, bo inaczej wychodzi dopiero przy
    pierwszym uruchomieniu apki - czyli wtedy, gdy ktoś już czeka na wynik.
    """
    czesci = []
    for etykieta, pobierz in (
        ("LLM", get_llm), ("ASR", get_asr),
        ("obrazy", get_images), ("wyszukiwanie", get_search),
    ):
        try:
            provider = pobierz()
        except Exception as e:                      # log startowy nie może wywalić startu
            czesci.append(f"{etykieta}: BŁĄD ({type(e).__name__})")
            continue
        # Atrapy nie mają `api_key_env` i słusznie - nie ma czego brakować.
        brakuje = hasattr(provider, "api_key_env") and not getattr(provider, "api_key", "")
        czesci.append(
            f"{etykieta}: {provider.name}"
            + (f" (BRAK {provider.api_key_env})" if brakuje else "")
        )
    return " | ".join(czesci)
