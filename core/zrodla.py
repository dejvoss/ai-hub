"""Katalog zaufanych źródeł - pamięć, którą agent potrafi rozszerzyć.

Wcześniej lista domen była słownikiem w kodzie apki: żeby dołożyć źródło,
trzeba było wydać nową wersję. Teraz wbudowane presety nadal są w kodzie
(bo są częścią tego, co hub potrafi od razu), a dopisane leżą w pamięci
w DATA_DIR - poza repozytorium, przeżywają restart, da się je poprawić edytorem.

Dlaczego w `core`, a nie w apce: czytają go DWIE apki - asystent badawczy
i wyszukiwarka źródeł - a apki nie mogą importować się nawzajem. To ten sam
powód, dla którego w core wylądował `srt.py`.

Samo przechowywanie robi `core/pamiec.py`. Tutaj jest tylko słownictwo źródeł:
domeny, etykieta do formularza i opis, który trafia do promptu Discovery.
Przestrzeń nazw jest jawna, więc druga apka albo drugi agent może mieć własną
- to nie jest jeden globalny worek.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

from core.config import get_settings
from core.pamiec import Katalog

# Presety, które hub ma od razu po instalacji. Opis nie jest dokumentacją -
# trafia do promptu Discovery i to po nim model poznaje, kiedy sięgnąć
# po dane źródło.
WBUDOWANE: dict[str, dict] = {
    "hackernews": {
        "etykieta": "społeczność - Hacker News",
        "opis": "dyskusje i opinie społeczności technicznej",
        "domeny": ["news.ycombinator.com"],
    },
    "academic": {
        "etykieta": "nauka - arXiv, SSRN",
        "opis": "publikacje naukowe, preprinty, badania",
        "domeny": ["arxiv.org", "papers.ssrn.com"],
    },
    "python": {
        "etykieta": "dokumentacja Pythona - docs, PEP",
        "opis": "oficjalna dokumentacja języka Python i PEP-y",
        "domeny": ["docs.python.org", "peps.python.org", "realpython.com"],
    },
}

def z_configu() -> dict[str, dict]:
    """Zestawy wpisane w `config.yaml`, sekcja `zrodla:`.

    Po co osobna warstwa: pamięć siedzi w DATA_DIR, a DATA_DIR jest wyłączony
    z wdrożenia - i słusznie, bo rsync z `--delete` skasowałby bazę na serwerze.
    Skutek był taki, że wszystko, czego agent nauczył się lokalnie, zostawało
    lokalnie, a serwer startował z pustym katalogiem.

    Ta warstwa jest na to odpowiedzią: źródło sprawdzone i warte utrwalenia
    przepisujesz do `config.yaml`, czyli do repozytorium, i jedzie z każdym
    wdrożeniem. Wpisy z configu są, jak wbudowane, tylko do odczytu - żeby
    skasować, usuwasz je z pliku.
    """
    return get_settings().raw.get("zrodla") or {}


def stale() -> dict[str, dict]:
    """Wszystko, czego NIE MOŻNA usunąć z panelu: kod plus config."""
    return {**WBUDOWANE, **z_configu()}


# Jedna przestrzeń dzielona przez asystenta badawczego i wyszukiwarkę źródeł -
# bo to jest DOKŁADNIE ta sama wiedza: gdzie warto szukać. Apka z własnym
# zestawem źródeł zakłada własną przestrzeń, nie dopisuje się do tej.
#
# Wbudowanych NIE podajemy przy tworzeniu: byłyby wtedy policzone raz, przy
# imporcie, a warstwa z `config.yaml` doszłaby dopiero po wczytaniu ustawień.
# Trzy warstwy składamy w presety(), od najsłabszej: kod -> config.yaml ->
# pamięć instancji. Ta sama kolejność co przy plikach .env i z tego samego
# powodu: rzecz bliższa konkretnej maszynie ma prawo nadpisać ogólną.
KATALOG = Katalog("researcher.zrodla")


def presety() -> dict[str, dict]:
    """Kod, potem config.yaml, potem pamięć instancji. Późniejszy wygrywa."""
    return {**stale(), **KATALOG.dopisane()}


def domeny(nazwa: str) -> list[str]:
    return list(presety().get(nazwa, {}).get("domeny", []))


def opcje_formularza() -> list[dict]:
    """Pozycje pola „Gdzie szukać". Czytane przy KAŻDYM renderowaniu formularza,
    więc źródło dopisane minutę temu jest już na liście - bez restartu huba."""
    stale = [
        {"value": "auto", "label": "auto - niech agent zdecyduje"},
        {"value": "news", "label": "nowości - ostatnie 24 godziny"},
    ]
    z_katalogu = [
        {"value": nazwa, "label": p.get("etykieta", nazwa)}
        for nazwa, p in sorted(presety().items())
    ]
    return stale + z_katalogu + [{"value": "web", "label": "ogólnie - cały internet"}]


def opis_dla_promptu() -> str:
    """Lista presetów dla modułu Discovery. Dzięki temu `auto` potrafi wybrać
    źródło dopisane po starcie huba - prompt nie jest wpisany na sztywno."""
    return "\n".join(
        f"  - {nazwa}: {p.get('opis', p.get('etykieta', nazwa))}"
        for nazwa, p in sorted(presety().items())
    )


def dodaj(nazwa: str, *, etykieta: str, opis: str, domeny_: list[str],
          przez: str = "", powod: str = "") -> dict:
    """Dopisuje albo poszerza preset. Zwraca wpis po zmianie.

    Domeny dokładamy do istniejących zamiast podmieniać: drugie wyszukiwanie
    na ten sam temat zwykle znajduje kolejne miejsca, a nie te same. Kto i po
    co dopisał, zostaje w pamięci - przy zapisie bez pytania o zgodę ślad jest
    jedynym sposobem, żeby po tygodniu zrozumieć, skąd się wzięło dziwne źródło.
    """
    czyste = [d for d in dict.fromkeys(d.strip().lower() for d in domeny_) if d]
    if not czyste:
        raise ValueError("Preset bez ani jednej domeny nie ma czego przeszukiwać.")

    wpis = presety().get(nazwa) or {
        "etykieta": etykieta or nazwa,
        "opis": opis or "",
        "domeny": [],
        "dodane": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "dodane_przez": przez,
        "powod": powod,
    }
    wpis = {**wpis, "domeny": list(dict.fromkeys(list(wpis.get("domeny", [])) + czyste))}
    return KATALOG.zapisz(nazwa, wpis)


def usun(nazwa: str) -> bool:
    """Usuwa preset dopisany. Wbudowanego nie da się skasować."""
    return KATALOG.usun(nazwa)




def jako_yaml_do_configu() -> str:
    """Zestawy DOPISANE, w postaci gotowej do wklejenia w `config.yaml`.

    To jest cała ścieżka utrwalania: agent znajduje źródła na maszynie
    roboczej, Ty przeglądasz je w panelu, a sprawdzone przenosisz do repo
    jednym kopiuj-wklej. Bez tego jedyną drogą byłoby przepisywanie domen
    z ekranu albo kopiowanie pliku z wolumenu dockerowego na serwer.
    """
    import yaml as _yaml

    dopisane = {n: p for n, p in presety().items() if n not in stale()}
    if not dopisane:
        return ""
    czyste = {
        n: {"etykieta": p.get("etykieta", n), "opis": p.get("opis", ""),
            "domeny": list(p.get("domeny", []))}
        for n, p in sorted(dopisane.items())
    }
    return _yaml.safe_dump({"zrodla": czyste}, allow_unicode=True, sort_keys=False)


def jako_json() -> str:
    """Do wypisania w logu albo w raporcie - bez zaskoczeń z YAML-em."""
    return json.dumps(presety(), ensure_ascii=False, indent=2)
