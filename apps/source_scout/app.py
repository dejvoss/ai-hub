"""Wyszukiwarka źródeł - apka, która rozszerza pamięć huba.

Reszta apek czyta katalog zaufanych źródeł. Ta jedna go DOPISUJE, więc jest
w całym hubie jedynym miejscem, które zmienia konfigurację bez udziału
człowieka. Dlatego cały jej ciężar leży w weryfikacji.

Weryfikacja jest EMPIRYCZNA, nie promptowa. Sam prompt zawsze będzie słaby,
bo model ocenia wtedy domenę, której nie widział - a o stronach mówi z pamięci
sprzed roku. Tutaj kolejność jest odwrotna:

  1. kandydaci pochodzą z ADRESÓW, które wyszukiwarka faktycznie zwróciła
     (model ich nie wymyśla - może co najwyżej nie zauważyć),
  2. każdy kandydat dostaje PRÓBNE WYSZUKIWANIE ograniczone do jego domeny,
  3. domena, która nie zwróciła nic, odpada w kodzie - bez pytania modelu,
  4. dopiero to, co przeszło próbę, idzie do oceny, już z dowodami na stole.

Punkt 3 jest tym, co odróżnia weryfikację od życzenia. Model nie ma szansy
obronić źródła, które fizycznie nic nie zwraca.
"""
from __future__ import annotations

import re
from urllib.parse import urlparse

import logging

from apps.source_scout import prompts
from apps.source_scout.schema import WerdyktZrodla, zbuduj_propozycje
from core import jezyki as jez
from core import zrodla

# Ile domen bierzemy na warsztat. Każda kosztuje jedno wyszukiwanie i jedno
# wywołanie modelu, więc to jest wprost budżet uruchomienia.
# Kilka zapytań z różnych kombinacji zwraca ~20 domen, więc testowanie pięciu
# marnowało większość tego, co dała faza szukania. Ósemka mieści się w budżecie,
# bo próby przerywają się przy pierwszym trafieniu.
MAX_KANDYDATOW = 8
# Ile wyników ma dać jedno szerokie wyszukiwanie.
SZEROKOSC = 8
# Ile zapytań szukających stron puszczamy na język. Model układa ich więcej,
# ale każde to osobne wywołanie API - a przy dwóch językach i pięciu
# zapytaniach robi się z tego dziesięć wyszukiwań na jedno uruchomienie.
MAKS_SZUKAN_NA_JEZYK = 3
# Ile prób wolno wykonać dla JEDNEGO kandydata, licząc wszystkie języki razem.
# Bez tego limitu pięciu kandydatów przy trzech językach i czterech
# sformułowaniach to sześćdziesiąt wywołań.
MAKS_PROB_NA_KANDYDATA = 4
# Ile wyników musi zwrócić próba, żeby domena poszła do OCENY MODELU.
# Jeden, nie dwa: kod ma odrzucać wyłącznie przypadek jednoznaczny - stronę,
# która na ten temat nie ma nic. Przy progu dwóch odpadała mała, wyspecjalizowana
# strona z jednym mocnym wynikiem, i to zanim model zdążył ją zobaczyć.
# Ilu trafień wystarcza, żeby uznać źródło za regularne, rozstrzyga model -
# dostaje ich liczbę w prompcie.
MIN_TRAFIEN = 1

# Domeny, które zawsze coś zwrócą i nigdy nie są źródłem: wyszukiwarki,
# serwisy społecznościowe, skracacze adresów. Bez tej listy pierwszym
# "źródłem" każdego tematu byłby Facebook.
ODPADA = (
    "google.", "bing.", "duckduckgo.", "yahoo.", "yandex.",
    "facebook.", "instagram.", "tiktok.", "twitter.", "x.com", "linkedin.",
    "pinterest.", "youtube.", "youtu.be",
    "bit.ly", "t.co", "tinyurl.", "translate.goog", "webcache.",
)

NAZWA = re.compile(r"^[a-z0-9][a-z0-9-]{1,31}$")

log = logging.getLogger(__name__)

MANIFEST = {
    "slug": "source-scout",
    "name": "Źródła: znajdź i sprawdź",
    "description": "Szuka stron publikujących dany rodzaj materiałów, sprawdza je "
                   "próbnym wyszukiwaniem i dopisuje do katalogu asystenta.",
    "icon": "🧭",
    "tag": "research",
    "kind": "task",
    "cost": 1,
    # Do MAX_KANDYDATOW prób plus szerokie wyszukiwanie plus tyleż ocen modelu -
    # to trwa dłużej niż zwykłe pytanie, stąd własny limit.
    "timeout": 1800,
    "accepts": [],
    "produces": "text",
    "uses": "llm",
    "inputs": [
        {
            "name": "topic",
            "type": "textarea",
            "label": "Jakich źródeł szukasz",
            "rows": 3,
            "required": True,
            "placeholder": "np. aukcje sprzętu komputerowego z likwidacji firm",
        },
        {
            "name": "nazwa",
            "type": "text",
            "label": "Nazwa zestawu (zostaw puste, żeby agent zaproponował)",
            "required": False,
            "placeholder": "np. likwidacje-firm",
        },
        {
            "name": "jezyki",
            "type": "multiselect",
            "label": "Języki wyszukiwania",
            "options": jez.JEZYKI,
            "default": jez.DOMYSLNE,
            "hint": f"każdy język to osobne wyszukiwanie i osobna próba — "
                    f"maksymalnie {jez.MAKS}",
        },
        {
            "name": "zapisz",
            "type": "select",
            "label": "Co zrobić ze sprawdzonymi źródłami",
            "options": [
                {"value": "tak", "label": "dopisz do katalogu"},
                {"value": "nie", "label": "tylko pokaż propozycję, nic nie zapisuj"},
            ],
            "default": "tak",
        },
    ],
}


def _domena(url: str) -> str:
    """Nazwa hosta bez 'www.'. Bierzemy ją z ADRESU zwróconego przez
    wyszukiwarkę, nigdy z odpowiedzi modelu - zmyślonej domeny nie da się
    odróżnić od prawdziwej, a tu decyduje o tym, gdzie hub będzie szukał."""
    host = (urlparse(url).hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


def _kandydaci(hits: list, znane: set[str]) -> tuple[list[str], list[str]]:
    """Dzieli domeny z wyników na nowych kandydatów i te, które już znamy.

    Zwracamy OBIE listy, bo "ta strona jest już w katalogu" to informacja dla
    człowieka, a nie szczegół implementacyjny. Po cichu pominięta domena
    wygląda w raporcie jak przeoczenie agenta.

    Kolejność ma znaczenie: wyszukiwarka układa wyniki po trafności, więc
    to, co wyżej, ma większą szansę być właściwym miejscem.
    """
    nowi: list[str] = []
    juz_znane: list[str] = []
    for h in hits:
        d = _domena(h.url)
        if not d or any(z in d for z in ODPADA):
            continue
        if d in znane:
            if d not in juz_znane:
                juz_znane.append(d)
            continue
        if d not in nowi:
            nowi.append(d)
    return nowi[:MAX_KANDYDATOW], juz_znane


def _proba(ctx, domena: str, zapytania: list) -> tuple[list, str]:
    """Próbne wyszukiwanie ograniczone do jednej domeny. To jest ta weryfikacja.

    Przechodzimy języki, a w każdym kilka SFORMUŁOWAŃ, i przerywamy przy
    pierwszym trafieniu. Dwie rzeczy, które bez tego nie działają:

    * Niemiecka giełda odpytana polskim zapytaniem zwraca zero i wypada jako
      bezużyteczna - wielojęzyczne szukanie bez wielojęzycznej próby wyrzuca
      dokładnie te źródła, dla których je włączono.
    * Jedno sformułowanie to loteria. Sprawdzone na żywym API, ta sama domena:
      „licytacja komputery laptopy monitory" - zero wyników, „sprzedaż majątku
      upadłego ruchomości" - cztery. Ta sama myśl, inne słowa.

    Awarię pojedynczej próby traktujemy jak brak wyników: jedna niedostępna
    domena nie może przerwać sprawdzania pozostałych, które już kosztowały.
    """
    wykonane = 0
    for z in zapytania:
        for pytanie in z.proba:
            if wykonane >= MAKS_PROB_NA_KANDYDATA:
                return [], ""
            wykonane += 1
            try:
                # `proba`, nie `szukanie`: tamto szuka STRON publikujących temat,
                # a wewnątrz jednej domeny pytanie "gdzie to jest" nie ma sensu.
                trafienia = ctx.search.search(pytanie, max_results=5,
                                              include_domains=[domena])
            except Exception:
                trafienia = []
            if len(trafienia) >= MIN_TRAFIEN:
                return trafienia, z.jezyk
    return [], ""


def _znaleziska_dla_modelu(hits: list) -> str:
    return "\n".join(
        f"- {h.title} ({h.url})\n  {(h.content or '')[:300].strip()}" for h in hits
    )


def _zestaw(propozycja, z_formularza: str, istniejace: dict) -> tuple[str, str, str]:
    """Nazwa, etykieta i opis zestawu, do którego trafią źródła.

    Kolejność pierwszeństwa: formularz, potem decyzja modelu. Gdy model wskazał
    zestaw istniejący, etykietę i opis bierzemy Z KATALOGU - jego wersja tych
    pól byłaby kolejną parafrazą i zaraz mielibyśmy dwa zestawy o tej samej
    nazwie i różnych etykietach.
    """
    reczna = (z_formularza or "").strip().lower().replace(" ", "-")
    if reczna and NAZWA.match(reczna):
        w = istniejace.get(reczna, {})
        return reczna, w.get("etykieta", reczna), w.get("opis", "")

    z = propozycja.zestaw
    if getattr(z, "rodzaj", "nowy") == "istniejacy":
        # Nazwa jest typu Literal z katalogu, więc na pewno tam jest.
        w = istniejace[z.nazwa]
        return z.nazwa, w.get("etykieta", z.nazwa), w.get("opis", "")

    czysta = (z.nazwa or "").strip().lower().replace(" ", "-")
    if not NAZWA.match(czysta):
        raise ValueError(
            "Nie udało się ustalić poprawnej nazwy zestawu. Podaj ją w formularzu: "
            "małe litery, cyfry i myślnik, od 2 do 32 znaków."
        )
    return czysta, z.etykieta[:40], z.opis


def _dopilnuj_zapytan(propozycja, wybrane: list[str], temat: str) -> None:
    """Poprawia to, czego prompt nie dopilnował. Kod bije instrukcję.

    Dwie rzeczy wyszły na prawdziwych przebiegach:

    * Model dokłada języki, o które nikt nie prosił - poproszony o sam polski
      oddał cztery. Wybór języków należy do użytkownika, bo to on płaci za
      każde wyszukiwanie, więc nadmiar odcinamy.
    * Model gubi PRZEDMIOT w co drugim zapytaniu: „sprzedaż majątku upadłego
      ruchomości" znajdzie giełdę maszyn budowlanych i uzna ją za źródło
      sprzętu komputerowego. Nie da się tego sprawdzić w kodzie dla dowolnego
      języka, ale da się ZAGWARANTOWAĆ jedną próbę, w której przedmiot na
      pewno jest: własne słowa użytkownika. Idzie pierwsza.
    """
    pasujace = [z for z in propozycja.zapytania if z.jezyk in wybrane]
    # Gdy model nie trafił w ani jeden wybrany język, zostawiamy co jest -
    # puste zapytania oznaczałyby zadanie bez wyszukiwania.
    propozycja.zapytania = pasujace or propozycja.zapytania[: len(wybrane)]
    pierwsze = propozycja.zapytania[0]
    if temat not in pierwsze.proba:
        pierwsze.proba = [temat] + list(pierwsze.proba)


def run(ctx, inputs: dict) -> dict:
    temat = (inputs.get("topic") or "").strip()
    if not temat:
        raise ValueError("Napisz, jakich źródeł mam poszukać.")
    zapisywac = (inputs.get("zapisz") or "tak") == "tak"

    wybrane = jez.normalizuj(inputs.get("jezyki"))

    ctx.progress(0.05, f"układam zapytania [{', '.join(wybrane)}]")
    istniejace = zrodla.presety()
    propozycja = ctx.llm.structured(
        temat,
        schema=zbuduj_propozycje(istniejace),
        system=prompts.propozycja(jez.opis(wybrane), zrodla.opis_dla_promptu()),
    )
    _dopilnuj_zapytan(propozycja, wybrane, temat)
    nazwa, etykieta, opis = _zestaw(propozycja, inputs.get("nazwa"), istniejace)

    # Szerokie wyszukiwanie RAZ NA JĘZYK. Polskie i angielskie zapytanie
    # trafiają w zupełnie inne strony - to jest cały sens wielojęzyczności.
    # Zapytania z RÓŻNYCH kombinacji trafiają w różne strony - jedno hasło,
    # choćby najlepsze, zwraca w kółko te same trzy portale.
    plan_szukan = [(z.jezyk, q)
                   for z in propozycja.zapytania
                   for q in z.szukanie[:MAKS_SZUKAN_NA_JEZYK]]
    szerokie: list = []
    widziane: set[str] = set()
    bledy: list[str] = []
    for i, (jezyk, q) in enumerate(plan_szukan):
        ctx.progress(0.08 + 0.14 * i / max(1, len(plan_szukan)),
                     f"szukam stron [{jezyk}]: {q[:40]}")
        try:
            for h in ctx.search.search(q, max_results=SZEROKOSC):
                if h.url not in widziane:
                    widziane.add(h.url)
                    szerokie.append(h)
        except Exception as e:
            # Jedno zapytanie mniej to nie powód, żeby przerywać - ale zliczamy.
            # Połykane po cichu awarie dawały raport "nic nie znalazłem, opisz
            # temat konkretniej", czyli obwiniały użytkownika za awarię API.
            bledy.append(f"{type(e).__name__}: {e}")
            log.warning("Wyszukiwanie '%s' nie powiodło się: %s", q[:60], e)

    if bledy and not szerokie:
        # Żadne zapytanie nie przeszło - to jest awaria, nie brak wyników.
        raise RuntimeError(
            f"Wyszukiwarka nie odpowiedziała na żadne z {len(plan_szukan)} zapytań. "
            f"Ostatni błąd: {bledy[-1][:200]}"
        )

    # Sprawdzenie pamięci: domeny, które już mamy, nie idą na próbę - to byłby
    # wydatek za potwierdzenie tego, co hub wie od dawna.
    znane = {d for p in istniejace.values() for d in p.get("domeny", [])}
    kandydaci, juz_w_pamieci = _kandydaci(szerokie, znane)
    # Liczby z przebiegu trafiają do raportu. Bez nich "nie znalazłem źródeł"
    # znaczy jednocześnie "wyszukiwarka padła", "wszystko już mam" i "same
    # portale społecznościowe" - a to trzy różne rzeczy do zrobienia.
    przebieg = {
        "zapytan": len(plan_szukan),
        "nieudanych": len(bledy),
        "trafien": len(szerokie),
        "domen": len({_domena(h.url) for h in szerokie}),
        "odcietych": len({_domena(h.url) for h in szerokie
                          if any(z in _domena(h.url) for z in ODPADA)}),
        "kandydatow": len(kandydaci),
    }
    if not kandydaci:
        return _raport(temat, nazwa, etykieta, opis, propozycja, [], [], zapisywac,
                       juz_w_pamieci=juz_w_pamieci, nic_nowego=True, przebieg=przebieg)

    przyjete: list[tuple[str, WerdyktZrodla, int, str]] = []
    odrzucone: list[tuple[str, str]] = []

    for i, domena in enumerate(kandydaci):
        ctx.progress(0.25 + 0.65 * i / len(kandydaci), f"sprawdzam {domena}")
        trafienia, jezyk = _proba(ctx, domena, propozycja.zapytania)

        # Twardy warunek, rozstrzygany w kodzie: domena, która w ŻADNYM
        # z języków nie zwraca nic na ten temat, jest bezużyteczna jako źródło.
        # Model nie dostaje szansy, żeby jej bronić.
        if len(trafienia) < MIN_TRAFIEN:
            uzyte = ", ".join(z.jezyk for z in propozycja.zapytania)
            odrzucone.append((domena, f"w żadnym z języków ({uzyte}) nie ma na tej "
                                      "stronie treści na ten temat"))
            continue

        werdykt = ctx.llm.structured(
            "Oceń tę domenę zgodnie z zasadami.",
            schema=WerdyktZrodla,
            system=prompts.werdykt(temat, domena, _znaleziska_dla_modelu(trafienia),
                                   len(trafienia)),
        )
        # Trzy warunki, nie jeden. Sprawdzone na prawdziwym przebiegu: model
        # przyjmował domeny, o których sam pisał "potencjalnie oferuje" albo
        # "nie specjalizuje się" - bo "średnia pewność" mieści niepewność.
        # Wskazanie KONKRETNEGO znaleziska jest tu najostrzejszym sitem: jeśli
        # nie potrafi go nazwać, to znaczy, że go nie ma.
        if not werdykt.przydatne:
            odrzucone.append((domena, werdykt.powod))
        elif werdykt.pewnosc == "low":
            odrzucone.append((domena, f"niska pewność: {werdykt.powod}"))
        elif not (werdykt.dowod or "").strip():
            odrzucone.append((domena, "nie wskazał ani jednego znaleziska "
                                      f"potwierdzającego temat: {werdykt.powod}"))
        else:
            przyjete.append((domena, werdykt, len(trafienia), jezyk))

    if przyjete and zapisywac:
        ctx.progress(0.95, "dopisuję do katalogu")
        zrodla.dodaj(
            nazwa,
            etykieta=etykieta,
            opis=opis,
            domeny_=[d for d, _, _, _ in przyjete],
            przez=getattr(ctx.user, "email", ""),
            powod=temat[:200],
        )

    ctx.progress(1.0, "gotowe")
    return _raport(temat, nazwa, etykieta, opis, propozycja, przyjete, odrzucone,
                   zapisywac, juz_w_pamieci=juz_w_pamieci, przebieg=przebieg)


def _raport(temat, nazwa, etykieta, opis, propozycja, przyjete, odrzucone, zapisywac,
            juz_w_pamieci: list[str] | None = None, nic_nowego: bool = False,
            przebieg: dict | None = None) -> dict:
    PEWNOSC = {"high": "wysoka", "medium": "średnia", "low": "niska"}
    juz_w_pamieci = juz_w_pamieci or []
    linie = [f"# Źródła: {etykieta}", ""]

    if przyjete:
        czasownik = "Dopisano do katalogu" if zapisywac else "Przeszło weryfikację (nie zapisano)"
        linie += [f"## {czasownik}: `{nazwa}`", ""]
        for domena, w, ile, jezyk in przyjete:
            linie += [f"- **{domena}** — pewność {PEWNOSC.get(w.pewnosc, w.pewnosc)}, "
                      f"{ile} trafień w próbie ({jezyk})", f"  {w.powod}"]
            if w.dowod:
                linie += [f"  dowód: _{w.dowod}_"]
        if zapisywac:
            linie += ["", f"Zestaw **{etykieta}** jest już w polu "
                          "„Gdzie szukać” asystenta badawczego — bez restartu huba."]
        else:
            linie += ["", "Nic nie zapisano. Żeby dodać te źródła, uruchom ponownie "
                          "z opcją „dopisz do katalogu”."]
    else:
        linie += ["## Nie znalazłem NOWYCH źródeł, które przeszłyby weryfikację", ""]
        pb = przebieg or {}
        if nic_nowego and juz_w_pamieci:
            linie += ["Wszystko, co wyszukiwarka zwróciła, hub już zna — patrz niżej. "
                      "To znaczy, że katalog na ten temat jest kompletny, a nie że "
                      "szukanie się nie udało.", ""]
        elif pb.get("trafien", 0) == 0:
            linie += ["**Wyszukiwarka nie zwróciła ani jednego wyniku** na żadne "
                      f"z {pb.get('zapytan', 0)} zapytań. To nie jest kwestia "
                      "sformułowania tematu — zajrzyj w `/admin/logs`, tam widać "
                      "każde żądanie osobno.", ""]
        elif pb.get("kandydatow", 0) == 0:
            linie += [f"Wyszukiwarka zwróciła {pb.get('trafien')} wyników z "
                      f"{pb.get('domen')} domen, ale żadna nie nadaje się na "
                      "kandydata: wszystkie są albo już w katalogu, albo na liście "
                      "wykluczeń (wyszukiwarki, serwisy społecznościowe).", ""]
        else:
            linie += ["Spróbuj opisać temat konkretniej — zapytanie ma trafiać w strony, "
                      "które takie materiały publikują, a nie w pojedyncze ogłoszenie.", ""]

    # Sprawdzenie pamięci pokazujemy zawsze, gdy coś pominęliśmy: inaczej
    # wygląda to, jakby agent przeoczył oczywiste strony.
    if juz_w_pamieci:
        linie += ["", "## Pominięte — są już w katalogu", ""]
        linie += [f"- {d}" for d in juz_w_pamieci]

    if odrzucone:
        linie += ["", "## Odrzucone", ""]
        linie += [f"- **{d}** — {p}" for d, p in odrzucone]

    # Przebieg wypisujemy ZAWSZE, także przy sukcesie: to jedyny sposób, żeby
    # po fakcie odróżnić "wyszukiwarka padła" od "nic nie pasowało".
    if przebieg:
        linie += ["", "## Przebieg", "",
                  f"- zapytań szukających: {przebieg['zapytan']}"
                  + (f" (nieudanych: {przebieg['nieudanych']})"
                     if przebieg["nieudanych"] else ""),
                  f"- trafień: {przebieg['trafien']} z {przebieg['domen']} domen",
                  f"- odciętych listą wykluczeń: {przebieg['odcietych']}",
                  f"- już w katalogu: {len(juz_w_pamieci)}",
                  f"- sprawdzonych próbą: {przebieg['kandydatow']}"]

    jezyki = ", ".join(f"`{z.jezyk}`" for z in propozycja.zapytania)
    linie += ["", "---", f"Języki wyszukiwania: {jezyki}", ""]
    for z in propozycja.zapytania:
        linie += ["", f"**{z.jezyk}** — szukanie stron:"]
        linie += [f"- `{q}`" for q in z.szukanie[:MAKS_SZUKAN_NA_JEZYK]]
        linie += [f"**{z.jezyk}** — sprawdzanie treści:"]
        linie += [f"- `{q}`" for q in z.proba]
    linie += ["", f"_{opis}_"]

    return {
        "type": "text",
        "title": f"Źródła: {etykieta}"[:80],
        "content": "\n".join(linie),
        "meta": {
            "preset": nazwa,
            "przyjetych": len(przyjete),
            "odrzuconych": len(odrzucone),
            "juz_w_katalogu": len(juz_w_pamieci),
            "jezykow": len(propozycja.zapytania),
            **{f"przebieg_{k}": v for k, v in (przebieg or {}).items()},
            "zapisano": bool(przyjete and zapisywac),
            "szukan": sum(len(z.szukanie[:MAKS_SZUKAN_NA_JEZYK])
                          for z in propozycja.zapytania),
        },
    }
