"""Komiks, krok 1: scenarzysta. Pierwsza apka sesyjna w hubie.

Nie po to, żeby powstał komiks - po to, żeby firma bez ciekawego tematu
dostała ciekawy temat. Nikt nie wejdzie na fejsbuka firmy od prania dywanów;
fani Ryśka taksówkarza, któremu co odcinek ktoś brudzi fotel, znajdą się.

Dlaczego sesja, a nie formularz: drugie pytanie zależy od pierwszej odpowiedzi.
Badacz sprowadził „konwersację” do jednego pola i miał rację - tam pytanie było
ZAWSZE to samo. Tutaj inaczej szuka się bohatera dla firmy od dywanów, inaczej
dla warsztatu, a formularz obejmujący jedno i drugie miałby dwadzieścia pól,
z czego osiemnaście pustych.

Podział pracy z modelem jest wszędzie ten sam: **model ocenia i pisze, kod
decyduje, co dalej**. O które pole zapytać, ile razy dopytać i kiedy skończyć
wywiad - to wie kod. Model zostawiony z tym wyborem pyta drugi raz o to samo
albo ogłasza komplet po drugim pytaniu.
"""
from __future__ import annotations

import logging
import re

from apps.comics_script import prompts
from apps.comics_script.schema import (
    Odcinek,
    PoprawkaOdcinka,
    PoprawkaSerii,
    Propozycje,
    Seria,
    TuraWywiadu,
)
from core.pamiec import Katalog
from core.profil_firmy import POLA as POLA_PROFILU
from core.profil_firmy import wczytaj

log = logging.getLogger(__name__)

POLA = POLA_PROFILU
# Najwyżej dwa dopytania o jedno pole. Bez tego ktoś, kto po prostu nie zna
# odpowiedzi, utknie w przesłuchaniu - a „pytaj, aż będzie komplet” to przepis
# na dokładnie taką pętlę.
MAKS_DOPYTAN = 2
PRZESTRZEN = "komiks"
# Słowa, po których idziemy dalej. Reszta wypowiedzi to POPRAWKA, a nie zgoda -
# dlatego lista jest krótka i zamknięta: „pasuje mi, tylko zmień drugi" musi
# trafić do poprawiania, nie do akceptacji.
ZGODA = ("ok", "dobra", "tak", "jest ok", "pasuje", "zatwierdzam", "dawaj", "pisz")
# Jawna furtka na „wyrzuć to i wymyśl od nowa" - bez niej nie ma jak poprosić
# o całkowicie inną propozycję, gdy poprawki działają punktowo.
OD_NOWA = ("od nowa", "od zera", "wszystko inaczej", "zupełnie inne")

MANIFEST = {
    "slug": "comics-script",
    "name": "Komiks: scenarzysta",
    "description": "Rozmowa, z której wychodzi bohater, formuła serii i odcinki "
                   "na miesiąc. Zaczyna od profilu firmy i dopytuje o braki.",
    "icon": "📝",
    "tag": "llm",
    "kind": "session",
    "cost": 1,
    "accepts": ["company-profile", "text"],
    "produces": "comic-episode",
    "uses": "llm",
    "inputs": [
        {
            # To jest `config` z `start(ctx, config)`: fakty, o które nie ma
            # sensu pytać w czacie. Wywiad zaczyna się od tego, co już wiadomo.
            "name": "profil",
            "type": "textarea",
            "label": "Profil firmy — osiem pól z apki „Profil firmy”. Możesz poprawić przed startem.",
            "rows": 10,
            "required": True,
            "fill_from_artifact": "content",
        },
        {
            # Pierwsze pytanie, które przestawia całą resztę: właściciel ma
            # anegdoty w głowie, osoba od promocji ich nie ma i nie ma jak mieć.
            "name": "rola",
            "type": "select",
            "label": "Kim jesteś dla tej firmy",
            "options": [
                {"value": "właścicielem", "label": "właścicielem"},
                {"value": "pracownikiem", "label": "pracownikiem"},
                {"value": "osobą od promocji", "label": "zajmuję się jej promocją"},
            ],
        },
        {
            "name": "odcinkow",
            "type": "select",
            "label": "Ile odcinków (1–2 tygodniowo przez miesiąc)",
            "options": [{"value": str(n), "label": str(n)} for n in (4, 6, 8)],
            "default": "4",
        },
    ],
}


# --- pomocnicze --------------------------------------------------------------

def _wczytaj_profil(tekst: str) -> dict[str, dict]:
    """Osiem pól z treści artefaktu `company-profile`, opakowane w stan wywiadu.

    Samo czytanie linii „klucz: wartość" siedzi w `core/profil_firmy.py` - robią
    to trzy apki. Tutaj dokładamy tylko to, co jest sprawą TEJ rozmowy:
    czy pole wystarcza i ile razy już o nie pytaliśmy.
    """
    return {
        k: {"wartosc": v, "ok": bool(v), "dopytania": 0}
        for k, v in wczytaj(tekst).items()
    }


def _nastepne_pole(stan: dict) -> str | None:
    """O co zapytać teraz. Decyduje KOD, nie model.

    Kolejność jest stała, bo pola nie są równe: bez `jaki_problem` nie ma serii,
    a `czego_nie_wolno` można zostawić puste i nic się nie stanie.
    """
    for klucz in POLA:
        pole = stan.get(klucz, {})
        if not pole.get("ok") and pole.get("dopytania", 0) < MAKS_DOPYTAN:
            return klucz
    return None


def _slug(tekst: str) -> str:
    czysty = re.sub(r"[^a-z0-9]+", "-", (tekst or "").lower()).strip("-")
    return (czysty or "seria")[:31].rstrip("-") or "seria"


def _pamiec(ctx) -> Katalog:
    """Pamięć serii należy do OSOBY, nie do instancji - dwie firmy na jednym
    hubie nie mogą sobie nawzajem podmieniać bohatera."""
    return Katalog(PRZESTRZEN, uzytkownik=ctx.user.id)


def _opis_bohatera(stan: dict) -> str:
    b = stan.get("bohater") or {}
    return f"{b.get('imie', '?')} — {b.get('opis', '')}".strip(" —")


# --- fazy rozmowy ------------------------------------------------------------

def _zapytaj(ctx, stan: dict) -> dict:
    """Wywiad: pytamy o pierwsze brakujące pole."""
    pole = _nastepne_pole(stan["pola"])
    if pole is None:
        return _zaproponuj_bohaterow(ctx, stan)

    stan["pytane"] = pole
    tura = ctx.llm.structured(
        prompts.wywiad(pole, stan["pola"]),
        schema=TuraWywiadu,
        system=prompts.WYWIAD.format(rola=stan.get("rola", "właścicielem")),
    )
    return {"state": stan, "message": tura.pytanie}


def _zaproponuj_bohaterow(ctx, stan: dict) -> dict:
    p = ctx.llm.structured(prompts.bohater(stan["pola"]), schema=Propozycje,
                           system=prompts.BOHATER)
    stan["faza"] = "bohater"
    stan["kandydaci"] = [b.model_dump() for b in p.bohaterowie[:3]]
    lista = "\n\n".join(
        f"{i}. **{b['imie']}** — {b['opis']}\n   {b['dlaczego']}"
        for i, b in enumerate(stan["kandydaci"], start=1)
    )
    return {
        "state": stan,
        "message": "Mam komplet. Trzech kandydatów na bohatera:\n\n" + lista
                   + "\n\nNapisz numer albo opisz własnego.",
    }


def _zaproponuj_serie(ctx, stan: dict, uwaga: str = "") -> dict:
    pytanie = prompts.seria(stan["pola"], _opis_bohatera(stan), stan["ile_odcinkow"])
    if uwaga:
        pytanie += f"\n\nPoprzednia propozycja nie pasowała: {uwaga}"
    s = ctx.llm.structured(
        pytanie, schema=Seria,
        system=prompts.SERIA.format(ile=stan["ile_odcinkow"]),
    )
    stan["faza"] = "seria"
    stan["formula"] = s.formula
    stan["tytuly"] = s.tytuly[: stan["ile_odcinkow"]]
    lista = "\n".join(f"{i}. {t}" for i, t in enumerate(stan["tytuly"], start=1))
    return {
        "state": stan,
        "message": f"Formuła serii:\n{s.formula}\n\nOdcinki:\n{lista}\n\n"
                   "Napisz „ok”, żeby zacząć pisać, albo powiedz, co zmienić.",
    }


def _napisz_odcinek(ctx, stan: dict, uwaga: str = "") -> dict:
    numer = len(stan["napisane"])
    if numer >= len(stan["tytuly"]):
        stan["faza"] = "gotowe"
        return {"state": stan, "message": "Cała seria gotowa.", "done": True}

    pytanie = prompts.odcinek(
        _opis_bohatera(stan), stan["formula"], stan["tytuly"][numer],
        [o["tytul"] for o in stan["napisane"]], stan["pola"],
    )
    if uwaga:
        pytanie += f"\n\nPoprzednia wersja nie pasowała: {uwaga}"
    o = ctx.llm.structured(pytanie, schema=Odcinek, system=prompts.ODCINEK)

    stan["faza"] = "odcinki"
    stan["szkic"] = {"tytul": o.tytul, "linie": o.jako_linie()}
    return {
        "state": stan,
        "message": f"Odcinek {numer + 1}: {o.tytul}\n\n{o.jako_linie()}\n\n"
                   "„ok” zapisuje i pisze następny; cokolwiek innego to poprawka.",
    }


def _zgoda(wejscie: str) -> bool:
    """Czy to zgoda, czy poprawka. Zdanie dłuższe niż samo „ok" to poprawka -
    „pasuje mi, tylko zmień drugi" nie ma prawa przejść jako akceptacja."""
    t = wejscie.strip().lower().rstrip(".!")
    return t in ZGODA


def _od_nowa(wejscie: str) -> bool:
    t = wejscie.strip().lower()
    return any(fraza in t for fraza in OD_NOWA)


def _popraw_serie(ctx, stan: dict, uwaga: str) -> dict:
    """Zmienia TYLKO wskazane tytuły. Resztę przepisuje bez dotykania.

    Model widzi obecną wersję i zwraca łatkę: numery i nowe tytuły. Pozycji,
    których nie wymienił, kod nie rusza - więc nie da się „po drodze ulepszyć"
    punktów 2-4, o które nikt nie prosił.
    """
    tytuly = list(stan.get("tytuly") or [])
    poprawka = ctx.llm.structured(
        prompts.poprawka_serii(stan.get("formula", ""), tytuly, uwaga),
        schema=PoprawkaSerii,
        system=prompts.POPRAWKA,
    )

    zmienione = []
    for zmiana in poprawka.zmiany:
        if 1 <= zmiana.numer <= len(tytuly) and zmiana.tytul.strip():
            tytuly[zmiana.numer - 1] = zmiana.tytul.strip()
            zmienione.append(zmiana.numer)
    if poprawka.formula.strip():
        stan["formula"] = poprawka.formula.strip()

    if not zmienione and not poprawka.formula.strip():
        # Pusta łatka to brak zrozumienia, nie zgoda. Milczące pokazanie tej
        # samej wersji wyglądałoby jak zignorowanie prośby.
        return {
            "state": stan,
            "message": "Nie zrozumiałem, co zmienić. Napisz numer odcinka i nową "
                       "treść, np. „1: Dlaczego warto zamawiać kawę”. Jeśli mam "
                       "wymyślić serię zupełnie inaczej - napisz „od nowa”.",
        }

    stan["tytuly"] = tytuly
    lista = "\n".join(f"{i}. {t}" for i, t in enumerate(tytuly, start=1))
    co = ", ".join(str(n) for n in zmienione) or "sama formuła"
    return {
        "state": stan,
        "message": f"Zmieniłem: {co}. Reszta została bez zmian.\n\n"
                   f"Formuła serii:\n{stan.get('formula', '')}\n\nOdcinki:\n{lista}\n\n"
                   "Napisz „ok”, żeby zacząć pisać, albo powiedz, co jeszcze zmienić.",
    }


def _rozloz_linie(linie: str) -> list[tuple[str, str]]:
    """„N. opis | dialog" na pary. Format jest nasz własny, więc parsujemy go
    tak samo luźno, jak reżyser: linia bez kreski to scena bez dialogu."""
    sceny = []
    for linia in (linie or "").splitlines():
        linia = linia.strip()
        if not linia:
            continue
        linia = re.sub(r"^\d+[.)]\s*", "", linia)
        opis, _, dialog = linia.partition("|")
        sceny.append((opis.strip(), dialog.strip()))
    return sceny


def _zloz_linie(sceny: list[tuple[str, str]]) -> str:
    return "\n".join(
        f"{i}. {opis}" + (f" | {dialog}" if dialog else " |")
        for i, (opis, dialog) in enumerate(sceny, start=1)
    )


def _popraw_odcinek(ctx, stan: dict, uwaga: str) -> dict:
    """Zmienia TYLKO wskazane sceny. Pozostałe są bajt w bajt te same.

    To jest ta sama gwarancja co przy serii i z tego samego powodu: prośba
    o poprawę zdania w scenie czwartej nie ma prawa przepisać scen 1-3.
    """
    szkic = stan.get("szkic") or {}
    sceny = _rozloz_linie(szkic.get("linie", ""))
    if not sceny:
        return _napisz_odcinek(ctx, stan, uwaga=uwaga)

    poprawka = ctx.llm.structured(
        prompts.poprawka_odcinka(szkic.get("tytul", ""), _zloz_linie(sceny), uwaga),
        schema=PoprawkaOdcinka,
        system=prompts.POPRAWKA,
    )

    zmienione = []
    for zmiana in poprawka.zmiany:
        if not (1 <= zmiana.numer <= len(sceny)):
            continue
        opis, dialog = sceny[zmiana.numer - 1]
        if zmiana.opis.strip():
            opis = zmiana.opis.strip()
        if zmiana.dialog.strip():
            # „brak" to jedyny sposób, żeby dymek USUNĄĆ - puste pole znaczy
            # „nie ruszaj", więc musi być osobne słowo na wyczyszczenie.
            dialog = "" if zmiana.dialog.strip().lower() == "brak" else zmiana.dialog.strip()
        if (opis, dialog) != sceny[zmiana.numer - 1]:
            sceny[zmiana.numer - 1] = (opis, dialog)
            zmienione.append(zmiana.numer)

    if poprawka.tytul.strip():
        szkic["tytul"] = poprawka.tytul.strip()

    if not zmienione and not poprawka.tytul.strip():
        return {
            "state": stan,
            "message": "Nie zrozumiałem poprawki. Napisz numer sceny i nową treść, "
                       "np. „4: Anna odbiera paczkę | ANNA: Samo przyszło”. "
                       "Jeśli mam napisać odcinek zupełnie inaczej - napisz „od nowa”.",
        }

    szkic["linie"] = _zloz_linie(sceny)
    stan["szkic"] = szkic
    numer = len(stan.get("napisane") or []) + 1
    co = ", ".join(str(n) for n in zmienione) or "sam tytuł"
    return {
        "state": stan,
        "message": f"Zmieniłem scenę: {co}. Pozostałe zostały bez zmian.\n\n"
                   f"Odcinek {numer}: {szkic['tytul']}\n\n{szkic['linie']}\n\n"
                   "„ok” zapisuje i pisze następny; cokolwiek innego to kolejna poprawka.",
    }


# --- kontrakt sesji ----------------------------------------------------------

def start(ctx, config: dict) -> dict:
    profil = (config.get("profil") or "").strip()
    if not profil:
        raise ValueError("Wklej profil firmy — bez niego nie ma o czym rozmawiać.")

    try:
        ile = max(4, min(8, int(config.get("odcinkow") or 4)))
    except ValueError:
        ile = 4

    stan = {
        "faza": "wywiad",
        "rola": config.get("rola") or "właścicielem",
        "ile_odcinkow": ile,
        "pola": _wczytaj_profil(profil),
        "pytane": None,
        "napisane": [],
    }
    braki = [k for k in POLA if not stan["pola"][k]["ok"]]
    if not braki:
        return _zaproponuj_bohaterow(ctx, stan)

    wstep = (f"Z profilu mam {8 - len(braki)} z 8 pól. Dopytam o resztę "
             f"({len(braki)}), potem szukamy bohatera.\n\n")
    tura = _zapytaj(ctx, stan)
    return {"state": tura["state"], "message": wstep + tura["message"]}


def step(ctx, state: dict, wejscie: str) -> dict:
    stan = dict(state)
    faza = stan.get("faza", "wywiad")

    if faza == "wywiad":
        tura = ctx.llm.structured(
            f"{prompts.wywiad(stan['pytane'] or POLA[0], stan['pola'])}\n\n"
            f"Odpowiedź rozmówcy: {wejscie}",
            schema=TuraWywiadu,
            system=prompts.WYWIAD.format(rola=stan.get("rola", "właścicielem")),
        )
        # Model OCENIA, kod zapisuje i liczy dopytania. Odwrotnie - model
        # zapytałby drugi raz o to samo albo zgubił pole.
        for ocena in tura.oceny:
            pole = stan["pola"].get(ocena.pole)
            if pole is None:
                continue
            if ocena.wystarczajace and ocena.wartosc.strip():
                stan["pola"][ocena.pole] = {
                    "wartosc": ocena.wartosc.strip(), "ok": True,
                    "dopytania": pole.get("dopytania", 0),
                }
            elif ocena.pole == stan.get("pytane"):
                pole["dopytania"] = pole.get("dopytania", 0) + 1
                if ocena.wartosc.strip():
                    pole["wartosc"] = ocena.wartosc.strip()
        # Nikt nie odpowiedział na pytane pole - i tak liczymy dopytanie,
        # inaczej „nie wiem” zapętla rozmowę na jednym polu.
        pytane = stan["pola"].get(stan.get("pytane") or "")
        if pytane is not None and not pytane["ok"] and not any(
            o.pole == stan.get("pytane") for o in tura.oceny
        ):
            pytane["dopytania"] = pytane.get("dopytania", 0) + 1
        return _zapytaj(ctx, stan)

    if faza == "bohater":
        wybor = wejscie.strip()
        kandydaci = stan.get("kandydaci") or []

        # Numer szukamy W CAŁEJ wypowiedzi, nie na pierwszym znaku: „wybieram 2"
        # i „2." mają znaczyć to samo.
        numery = [int(z) for z in re.findall(r"\b([1-9])\b", wybor)
                  if 1 <= int(z) <= len(kandydaci)]
        if numery:
            stan["bohater"] = kandydaci[numery[0] - 1]
            return _zaproponuj_serie(ctx, stan)

        # „pasują mi bohaterzy" NIE jest opisem bohatera, a dokładnie to
        # trafiało wcześniej do stanu jako imię - i cała seria budowała się
        # wokół tego zdania. Krótka wypowiedź bez numeru to pytanie o numer,
        # nie dane.
        if len(wybor) < 30:
            return {
                "state": stan,
                "message": "Którego? Napisz numer (1-%d) albo opisz bohatera "
                           "własnymi słowami - imię, zawód, co go wyróżnia."
                           % max(1, len(kandydaci)),
            }

        stan["bohater"] = {"imie": wybor.split(",")[0][:60], "opis": wybor, "dlaczego": ""}
        return _zaproponuj_serie(ctx, stan)

    if faza == "seria":
        if _od_nowa(wejscie):
            return _zaproponuj_serie(ctx, stan, uwaga=wejscie)
        if not _zgoda(wejscie):
            return _popraw_serie(ctx, stan, wejscie)
        _zapamietaj(ctx, stan)
        return _napisz_odcinek(ctx, stan)

    if faza == "odcinki":
        if _od_nowa(wejscie):
            return _napisz_odcinek(ctx, stan, uwaga=wejscie)
        if not _zgoda(wejscie):
            return _popraw_odcinek(ctx, stan, wejscie)
        # Do pamięci trafia tylko odcinek ZAAKCEPTOWANY. Pamięć, do której
        # wpada wszystko, przestaje być pamięcią.
        stan["napisane"] = list(stan["napisane"]) + [stan.pop("szkic", {})]
        _zapamietaj(ctx, stan)
        return _napisz_odcinek(ctx, stan)

    return {"state": stan, "message": "Seria jest gotowa — zamknij rozmowę.", "done": True}


def _zapamietaj(ctx, stan: dict) -> None:
    try:
        _pamiec(ctx).zapisz(_slug(stan.get("bohater", {}).get("imie", "seria")), {
            "bohater": stan.get("bohater"),
            "formula": stan.get("formula"),
            "tytuly": stan.get("tytuly"),
            "odcinki": stan.get("napisane"),
            "marka": stan["pola"].get("marka", {}).get("wartosc", ""),
        })
    except Exception:
        # Pamięć to wygoda przy następnej serii, nie warunek tej rozmowy.
        log.exception("Nie udało się zapisać serii do pamięci")


def finish(ctx, state: dict) -> dict:
    stan = dict(state)
    odcinki = stan.get("napisane") or []
    if not odcinki and stan.get("szkic"):
        odcinki = [stan["szkic"]]

    # Treść jest CHAINOWANA do reżysera i parsowana linia po linii, więc
    # bohater, formuła i marka idą do metadanych - nie między sceny.
    tresc = "\n\n".join(
        f"## Odcinek {i}: {o.get('tytul', '')}\n{o.get('linie', '')}"
        for i, o in enumerate(odcinki, start=1)
    )
    return {
        "type": "comic-episode",
        "title": f"Seria: {stan.get('bohater', {}).get('imie', 'komiks')}",
        "content": tresc or "(nie zapisano żadnego odcinka)",
        "meta": {
            "bohater": _opis_bohatera(stan),
            "formula": stan.get("formula", ""),
            "marka": stan["pola"].get("marka", {}).get("wartosc", ""),
            "odcinkow": len(odcinki),
            "plan": ", ".join(stan.get("tytuly") or []),
        },
    }
