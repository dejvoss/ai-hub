#!/usr/bin/env python3
"""Leaderboard modeli: ten sam materiał, ten sam prompt, różne modele.

Uruchamiany ŚWIADOMIE, nie przy każdym zadaniu - to pomiar, nie telemetria.
Sens jest jeden: po wyniku apki nie widać, który model zawiódł, bo model,
który zmyśla, oddaje tekst równie gładki jak ten, który cytuje.

    python scripts/leaderboard.py                          # wszystkie zadania, katalog modeli z config.yaml
    python scripts/leaderboard.py company-profile          # jedno zadanie
    python scripts/leaderboard.py --modele qwen2.5-coder:14b,gemma4:e4b
    python scripts/leaderboard.py --razy 5 --material krotki-proza

Jak dołożyć apkę: plik `apps/<apka>/benchmark.py` z NAZWA, GLOWNA, MATERIALY
i `przebieg(llm, material)`. Runner znajdzie go sam - tak samo, jak rejestr
znajduje `app.py`. Wzorzec: `apps/company_profile/benchmark.py`.

Dlaczego to skrypt, a nie kawałek `core`: `core` NIGDY nie importuje apek,
a pomiar z definicji musi sięgnąć do ich kodu. Skrypty i testy mogą.
"""
from __future__ import annotations

import argparse
import importlib
import json
import pkgutil
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

KORZEN = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(KORZEN))


def znajdz_zadania() -> dict[str, object]:
    """Skanuje apps/ w poszukiwaniu modułów `benchmark`. Wzorzec z `registry.py`."""
    import apps

    znalezione = {}
    for info in pkgutil.iter_modules(apps.__path__):
        if not info.ispkg:
            continue
        try:
            modul = importlib.import_module(f"apps.{info.name}.benchmark")
        except ModuleNotFoundError:
            continue  # apka bez pomiaru to normalna apka, nie błąd
        slug = getattr(
            importlib.import_module(f"apps.{info.name}.app"), "MANIFEST", {}
        ).get("slug", info.name)
        znalezione[slug] = modul
    return znalezione


def materialy_zadania(modul, katalog_danych: Path) -> dict[str, str]:
    """Materiały z kodu + wszystko, co leży w DATA_DIR/leaderboard/materialy.

    Ta druga warstwa istnieje, żeby prawdziwe strony firm NIE trafiały do
    publicznego repozytorium, a pomiar i tak dało się powtórzyć u siebie.
    """
    wszystkie = dict(getattr(modul, "MATERIALY", {}))
    lokalne = katalog_danych / "leaderboard" / "materialy"
    if lokalne.is_dir():
        for plik in sorted(lokalne.glob("*.md")):
            wszystkie[plik.stem] = plik.read_text(encoding="utf-8")
    return wszystkie


def podsumuj(wartosci: list[float]) -> str:
    """Mediana i rozrzut. Jeden przebieg to anegdota, nie wynik.

    Zmierzone na własnej skórze: qwen2.5-coder dał kolejno 6, 3 i 3 - pierwszy
    przebieg wyglądał dwa razy lepiej niż prawda.
    """
    if not wartosci:
        return "—"
    mediana = statistics.median(wartosci)
    if len(wartosci) == 1:
        return f"{mediana:g}"
    return f"{mediana:g} ({min(wartosci):g}–{max(wartosci):g})"


def _modele_z_katalogu() -> list[str]:
    from core.config import get_settings

    return [m["id"] for m in get_settings().models_for() if m.get("id")]


def _zapisz(katalog_danych: Path, slug: str, wiersze: list[dict]) -> Path:
    plik = katalog_danych / "leaderboard" / f"{slug}.json"
    plik.parent.mkdir(parents=True, exist_ok=True)
    historia = []
    if plik.exists():
        historia = json.loads(plik.read_text(encoding="utf-8")).get("przebiegi", [])
    historia.extend(wiersze)
    plik.write_text(
        json.dumps({"przebiegi": historia}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return plik


def zmierz(slug: str, modul, modele: list[str], materialy: dict[str, str],
           razy: int) -> tuple[list[dict], str]:
    """Uruchamia pomiar i zwraca (wiersze do zapisu, tabela markdown)."""
    from core.providers import get_llm

    provider = get_llm()
    glowna = getattr(modul, "GLOWNA", "wynik")
    wiersze: list[dict] = []
    tabela: list[str] = []

    for material_nazwa, tresc in materialy.items():
        tabela.append(f"\n### Materiał: `{material_nazwa}` ({len(tresc)} znaków)\n")
        tabela.append(f"| model | {glowna} | pozostałe | błędy | czas |")
        tabela.append("|---|---|---|---|---|")
        wyniki_materialu = []

        for model in modele:
            zebrane: dict[str, list[float]] = {}
            bledy = 0
            czasy = []
            for _ in range(razy):
                llm = _z_modelem(provider, model)
                start = time.time()
                try:
                    metryki = modul.przebieg(llm, tresc)
                    for k, v in metryki.items():
                        zebrane.setdefault(k, []).append(float(v))
                except Exception as e:
                    bledy += 1
                    print(f"    {model}: {type(e).__name__}", file=sys.stderr)
                czasy.append(time.time() - start)

            wiersze.append({
                "kiedy": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "zadanie": slug,
                # Nazwa zadania i metryki idą DO PLIKU, bo panel admina czyta
                # te wyniki, a `core` nigdy nie importuje apek. Plik musi
                # opisywać sam siebie.
                "nazwa": getattr(modul, "NAZWA", slug),
                "glowna": glowna,
                "model": model,
                "provider": getattr(provider, "name", "?"),
                "material": material_nazwa,
                "razy": razy,
                "bledy": bledy,
                "metryki": {k: v for k, v in zebrane.items()},
                "sekundy": round(statistics.median(czasy), 1) if czasy else 0,
            })
            wyniki_materialu.append((model, zebrane, bledy, czasy))

        # Sortowanie po medianie głównej metryki - najlepszy na górze.
        wyniki_materialu.sort(
            key=lambda w: statistics.median(w[1].get(glowna, [0])) if w[1] else -1,
            reverse=True,
        )
        for model, zebrane, bledy, czasy in wyniki_materialu:
            reszta = ", ".join(
                f"{k}: {podsumuj(v)}" for k, v in zebrane.items() if k != glowna
            )
            tabela.append(
                f"| `{model}` | **{podsumuj(zebrane.get(glowna, []))}** | {reszta} | "
                f"{bledy or '—'} | {statistics.median(czasy):.0f}s |"
            )

    return wiersze, "\n".join(tabela)


def _z_modelem(provider, model: str):
    """Provider z przypiętym modelem - dokładnie ten sam sposób, co w zadaniu.

    Nie ustawiamy `provider.model` wprost: instancje są buforowane
    i współdzielone, więc wybór jednego pomiaru wyciekłby na następny.
    """
    from core.context import _WithModel

    return _WithModel(provider, model)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("zadanie", nargs="?", help="slug apki; brak = wszystkie")
    p.add_argument("--modele", help="lista po przecinku; brak = katalog z config.yaml")
    p.add_argument("--material", help="tylko ten materiał")
    p.add_argument("--razy", type=int, default=3, help="powtórzeń na model (domyślnie 3)")
    args = p.parse_args()

    from core.config import DATA_DIR

    katalog_danych = DATA_DIR
    zadania = znajdz_zadania()
    if args.zadanie:
        zadania = {k: v for k, v in zadania.items() if k == args.zadanie}
        if not zadania:
            print(f"Nie znam zadania '{args.zadanie}'. Są: {', '.join(znajdz_zadania())}")
            return 1

    modele = args.modele.split(",") if args.modele else _modele_z_katalogu()
    if not modele:
        print("Brak modeli do porównania - podaj --modele albo uzupełnij katalog w config.yaml.")
        return 1

    if args.razy < 3:
        print(f"Uwaga: {args.razy} przebieg(i) na model. Jeden przebieg to anegdota, "
              "nie wynik - przy zmianie promptu rób co najmniej 3.\n")

    for slug, modul in zadania.items():
        materialy = materialy_zadania(modul, katalog_danych)
        if args.material:
            materialy = {k: v for k, v in materialy.items() if k == args.material}
        if not materialy:
            print(f"{slug}: brak materiałów do pomiaru.")
            continue

        print(f"\n## {slug} — {getattr(modul, 'NAZWA', '')}")
        print(f"modele: {', '.join(modele)} | powtórzeń: {args.razy}")
        wiersze, tabela = zmierz(slug, modul, modele, materialy, args.razy)
        print(tabela)
        plik = _zapisz(katalog_danych, slug, wiersze)
        print(f"\nZapisane do {plik}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
