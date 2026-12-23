"""Profil firmy: z adresu strony i notatek robi osiem ustalonych faktów.

Pierwszy etap zarówno komiksów, jak i reklam produktowych - obie potrzebują
tego samego: co firma sprzedaje, czyj problem rozwiązuje i jak wygląda
rozwiązanie. Dlatego jest to osobna apka, a nie faza którejś z nich.

Celowo zadanie, a nie sesja: wypełnianie faktów nie wymaga rozmowy. Rozmowa
zaczyna się dopiero tam, gdzie odpowiedź może być bezużyteczna - czyli
w scenarzyście, który dopyta o pola cienkie albo puste. Tutaj artefakt gra
rolę edytowalnej tabelki: wstawia się go w pole tekstowe następnej apki
i tam poprawia.
"""
from __future__ import annotations

from apps.company_profile.prompts import SYSTEM, build
import re
from urllib.parse import urlparse

from apps.company_profile.schema import ETYKIETY, KOLEJNOSC, Profil

# Strony firmowe bywają ogromne (sklep, blog, regulamin). Model i tak czyta
# początek, a limit trzyma prompt w rozmiarze, który nie kosztuje fortuny.
ZNAKOW_ZE_STRONY = 20000
# Trzy zapytania, nie jedno: zmierzone przy wyszukiwarce źródeł, jedno trafia
# tam, gdzie trafiłoby jedno. Tu chodzi o trzy różne rzeczy - istnienie firmy,
# opinie klientów i zakres usług.
SZABLONY_ZAPYTAN = ("{n}", "{n} opinie klientów", "{n} usługi cennik")
TRAFIEN_NA_ZAPYTANIE = 5
ZNAKOW_Z_SIECI = 6000
# Ile materiału pokazać w zwijanym podglądzie przy wyniku. Całość idzie
# do pliku - podgląd ma odpowiadać na pytanie „czy ta strona w ogóle ma treść",
# a nie zastępować lekturę.
ZNAKOW_PODGLADU = 3000
# Poniżej tylu ustalonych pól wynik jest za ubogi, żeby cokolwiek z niego
# zbudować - i wtedy podpowiadamy szukanie w sieci zamiast milczeć.
UBOGI_PONIZEJ = 5

MANIFEST = {
    "slug": "company-profile",
    "name": "Profil firmy",
    "description": "Ze strony i notatek wyciąga osiem faktów o firmie: co sprzedaje, "
                   "czyj problem rozwiązuje, jak wygląda rozwiązanie.",
    "icon": "🏢",
    "tag": "llm",
    "kind": "task",
    "cost": 1,
    "accepts": ["text"],
    "produces": "company-profile",
    "uses": "llm",
    "inputs": [
        {
            "name": "nazwa",
            "type": "text",
            "label": "Nazwa firmy",
            "required": True,
        },
        {
            "name": "www",
            "type": "text",
            "label": "Adres strony (pobierzemy treść)",
            "required": False,
        },
        {
            # Domyślnie wyłączone: każdy przebieg to kredyty wyszukiwarki,
            # a przy firmie z porządną stroną nie wniesie nic.
            "name": "szukaj",
            "type": "checkbox",
            "label": "Poszukaj też wzmianek w sieci (opinie, katalogi, cenniki)",
            "default": "",
        },
        {
            # Facebooka i LinkedIna nie da się pobrać - stoją za logowaniem.
            # Wklejony tekst działa zawsze i zajmuje dziesięć sekund.
            "name": "notatki",
            "type": "textarea",
            "label": "Notatki: wizytówka Google, opinie klientów, tekst skopiowany "
                     "z Facebooka. Im więcej prawdziwych słów klientów, tym lepiej.",
            "rows": 8,
            "required": False,
            "fill_from_artifact": "content",
        },
    ],
}


def _slowa(tekst: str) -> set[str]:
    """Słowa dłuższe niż dwa znaki, bez znaków interpunkcyjnych i wielkości liter."""
    return {w for w in re.split(r"[^0-9a-ząćęłńóśźż]+", (tekst or "").lower()) if len(w) > 2}


def _pasuje(trafienie, slowa_nazwy: set[str], domena: str) -> bool:
    """Czy to trafienie na pewno dotyczy TEJ firmy.

    Najgroźniejszy tryb awarii tej apki: profil cudzej firmy o podobnej nazwie,
    wypełniony cytatami - czyli fałsz w przebraniu dowodu. Wyszukiwarka zwraca
    przy nazwie w rodzaju „Auto-Spa Kowalski" trzy inne firmy z trzech innych
    miast, więc odsiew musi być W KODZIE, zanim model cokolwiek zobaczy.

    Warunek: albo trafienie jest z domeny firmy, albo zawiera WSZYSTKIE
    znaczące słowa jej nazwy. Wolimy odrzucić za dużo niż wpuścić obcą firmę.
    """
    tekst = f"{trafienie.title} {trafienie.content} {trafienie.url}".lower()
    if domena and domena in tekst:
        return True
    return bool(slowa_nazwy) and slowa_nazwy <= _slowa(tekst)


def _z_sieci(ctx, nazwa: str, www: str) -> tuple[list[str], list[str]]:
    """Wzmianki o firmie z otwartej sieci, po odsianiu cudzych."""
    domena = (urlparse(www).netloc or "").lower().removeprefix("www.") if www else ""
    slowa_nazwy = _slowa(nazwa)
    kawalki: list[str] = []
    przebieg: list[str] = []
    widziane: set[str] = set()
    odrzucone = 0

    for szablon in SZABLONY_ZAPYTAN:
        zapytanie = szablon.format(n=nazwa)
        try:
            trafienia = ctx.search.search(zapytanie, max_results=TRAFIEN_NA_ZAPYTANIE)
        except Exception as e:
            przebieg.append(f"zapytanie „{zapytanie}”: NIE UDAŁO SIĘ — {e}")
            continue

        przyjete = 0
        for h in trafienia:
            if h.url in widziane:
                continue
            widziane.add(h.url)
            if not _pasuje(h, slowa_nazwy, domena):
                odrzucone += 1
                continue
            kawalki.append(f"# Z sieci: {h.url}\n\n{h.title}\n{h.content}")
            przyjete += 1
        przebieg.append(f"zapytanie „{zapytanie}”: {przyjete} z {len(trafienia)} pasuje")

    if odrzucone:
        przebieg.append(f"odrzucone jako inna firma: {odrzucone}")
    return kawalki, przebieg


def _material(ctx, www: str, notatki: str, nazwa: str = "", szukaj: bool = False) -> tuple[str, list[str]]:
    """Składa materiał z dwóch źródeł i mówi, co z każdego wyszło.

    Nieudane pobranie NIE przerywa zadania, jeśli są notatki - ale musi być
    widoczne. „Nie znalazłem" znaczące jednocześnie „strona nie odpowiada"
    i „strona nic nie mówi" to dokładnie ten komunikat, za który zapłaciliśmy
    w wyszukiwarce źródeł.
    """
    kawalki: list[str] = []
    przebieg: list[str] = []

    if www:
        try:
            tresc = ctx.search.pobierz(www)
            kawalki.append(f"# Strona {www}\n\n{tresc[:ZNAKOW_ZE_STRONY]}")
            przebieg.append(f"strona {www}: pobrano {len(tresc)} znaków")
        except Exception as e:
            przebieg.append(f"strona {www}: NIE UDAŁO SIĘ — {e}")

    if notatki:
        kawalki.append(f"# Notatki od użytkownika\n\n{notatki}")
        przebieg.append(f"notatki: {len(notatki)} znaków")

    if szukaj and nazwa:
        z_sieci, slad = _z_sieci(ctx, nazwa, www)
        przebieg.extend(slad)
        if z_sieci:
            kawalki.append("\n\n".join(z_sieci)[:ZNAKOW_Z_SIECI])

    return "\n\n".join(kawalki), przebieg


# Ile znaków cytatu musi się zgadzać, żeby uznać go za odnaleziony. Model
# bywa niechlujny na końcach (ucina zdanie, dokłada wielokropek), ale
# czterdzieści znaków pod rząd to już nie przypadek.
OKNO_CYTATU = 40


def _bez_spacji(tekst: str) -> str:
    return re.sub(r"[\s\u00a0]+", "", (tekst or "").lower())


def _cytat_w_materiale(cytat: str, material_bez_spacji: str) -> bool:
    """Czy ten „dosłowny fragment" naprawdę jest w materiale.

    Zmierzone na Bieliku i prawdziwej stronie firmowej: ZERO z ośmiu cytatów
    występowało w tekście. Model pisze prawdopodobnie brzmiące zdania
    marketingowe i podaje je jako fragmenty - a wtedy cała reguła dowodowa
    jest ozdobą, bo człowiek widzi cytat i przestaje sprawdzać.

    Prompt prosi o cytat, kod go SPRAWDZA. Porównujemy bez spacji i wielkości
    liter, bo łamanie wierszy w markdownie rozjeżdża dosłowność bez winy modelu.
    """
    igla = _bez_spacji(cytat)
    if len(igla) < OKNO_CYTATU:
        return bool(igla) and igla in material_bez_spacji
    return any(
        igla[i:i + OKNO_CYTATU] in material_bez_spacji
        for i in range(0, len(igla) - OKNO_CYTATU + 1, OKNO_CYTATU // 2)
    )


def _uporzadkuj(profil: Profil, material: str = "") -> dict[str, dict]:
    """Osiem pól, zawsze w tej samej kolejności, z regułą pustego pola.

    Reguła jest tu GWARANCJĄ KODU, nie prośbą w prompcie: pole bez dosłownego
    cytatu zostaje puste. Model, który raz wymyśli fakt o firmie, wymyśli go
    znowu - a wymyślony fakt przechodzi przez akceptację, bo wygląda jak
    własny.
    """
    bez_spacji = _bez_spacji(material)
    wynik: dict[str, dict] = {}
    for klucz in KOLEJNOSC:
        pole = getattr(profil, klucz)
        wartosc = (pole.wartosc or "").strip()
        skad = (pole.skad or "").strip()
        pewnosc = pole.pewnosc

        if not wartosc:
            wartosc, skad, pewnosc = "", "", "brak"
        elif not skad or not _cytat_w_materiale(skad, bez_spacji):
            # Wartość zostaje - bywa sensowna - ale przestaje udawać ustalenie.
            # „niepotwierdzone" nadaje KOD, nie model: model raportuje, kod sądzi.
            pewnosc = "niepotwierdzone"

        wynik[klucz] = {"wartosc": wartosc, "skad": skad, "pewnosc": pewnosc}
    return wynik


def _raport(pola: dict[str, dict], przebieg: list[str]) -> str:
    """Czytelny przegląd dla człowieka - trafia do metadanych, nie do treści.

    Treść artefaktu jest chainowana do następnej apki i parsowana linia po
    linii, więc dopisany do niej raport zamieniłby się tam w fałszywe pola.
    """
    linie = ["## Co ustaliłem\n"]
    for klucz in KOLEJNOSC:
        wpis = pola[klucz]
        stan = {
            "wprost": "ze strony",
            "wywnioskowane": "domyślam się",
            "niepotwierdzone": "SPRAWDŹ — nie znalazłem tego w materiale",
            "brak": "POWIEDZ MI",
        }[wpis["pewnosc"]]
        linie.append(f"**{ETYKIETY[klucz]}** — {stan}")
        linie.append(f"  {wpis['wartosc'] or '(puste)'}")
        if wpis["skad"]:
            linie.append(f"  cytat: „{wpis['skad'][:200]}”")
        linie.append("")
    linie.append("## Przebieg\n")
    linie.extend(f"- {p}" for p in przebieg)
    return "\n".join(linie)


def run(ctx, inputs: dict) -> dict:
    nazwa = (inputs.get("nazwa") or "").strip()
    if not nazwa:
        raise ValueError("Podaj nazwę firmy.")

    www = (inputs.get("www") or "").strip()
    notatki = (inputs.get("notatki") or "").strip()

    ctx.progress(0.1, "zbieram materiał")
    szukaj = bool(inputs.get("szukaj"))
    material, przebieg = _material(ctx, www, notatki, nazwa=nazwa, szukaj=szukaj)
    for wiersz in przebieg:
        ctx.emit(f"{wiersz}\n")

    if not material.strip():
        raise ValueError(
            "Nie mam z czego wyciągać. Podaj adres strony, który da się pobrać, "
            "albo wklej notatki — opis usługi, wizytówkę Google, opinie klientów."
        )

    pytanie = build(nazwa, material)
    ctx.emit(f"\n--- instrukcja ---\n{SYSTEM.strip()}\n")
    ctx.emit(f"\n--- materiał ({len(material)} znaków) ---\n{material[:800]}…\n\n")

    ctx.progress(0.4, "wyciągam fakty")
    profil = ctx.llm.structured(pytanie, schema=Profil, system=SYSTEM)
    pola = _uporzadkuj(profil, material)

    raport = _raport(pola, przebieg)
    ctx.emit(raport + "\n")
    ctx.progress(1.0, "gotowe")

    # Treść: osiem linii „klucz: wartość" i nic więcej. Czytelne dla człowieka,
    # trywialne do rozłożenia dla następnej apki, a puste pole widać gołym okiem.
    tresc = "\n".join(f"{klucz}: {pola[klucz]['wartosc']}" for klucz in KOLEJNOSC)
    braki = [ETYKIETY[k] for k in KOLEJNOSC if not pola[k]["wartosc"]]
    # Dwie różne liczby i obie muszą być widoczne. „8/8 wypełnionych" przy
    # zerze potwierdzonych to wynik, który wygląda na gotowy, a nie jest.
    potwierdzone = [k for k in KOLEJNOSC if pola[k]["pewnosc"] in ("wprost", "wywnioskowane")]

    # Ubogi wynik ma powiedzieć, CO z nim zrobić. Samo "2/8" zostawia człowieka
    # z pytaniem, czy to wina firmy, strony, czy nasza.
    podpowiedz = ""
    if len(potwierdzone) < UBOGI_PONIZEJ:
        podpowiedz = (
            "Mało tu potwierdzonych ustaleń. "
            + ("Zaznacz „poszukaj wzmianek w sieci” — opinie klientów bywają "
               "lepszym materiałem niż strona firmy. " if not szukaj else "")
            + "Możesz też wkleić w notatki wizytówkę Google albo kilka opinii."
        )
        ctx.emit("\n" + podpowiedz + "\n")

    # Materiał zapisujemy jako plik przy artefakcie. Bez tego nie da się
    # rozstrzygnąć najczęstszego pytania przy słabym wyniku: czy model zmyślał,
    # czy po prostu ze strony nic sensownego nie wyszło. Teraz widać dokładnie
    # to, co widział model - a że strony z animowanym tekstem wychodzą
    # z ekstrakcji posklejane („Nadajemywydarzeniom rozmach"), bywa to
    # rozstrzygnięcie w jedną stronę.
    return {
        "type": "company-profile",
        "title": f"Profil: {nazwa}",
        "content": tresc,
        "path": ctx.artifacts.store_bytes(".md", material.encode("utf-8")),
        "meta": {
            "nazwa": nazwa,
            "marka": pola["marka"]["wartosc"] or nazwa,
            "wypelnione": f"{len(KOLEJNOSC) - len(braki)}/{len(KOLEJNOSC)}",
            "potwierdzone_cytatem": f"{len(potwierdzone)}/{len(KOLEJNOSC)}",
            "do_uzupelnienia": ", ".join(braki) or "nic",
            **({"podpowiedz": podpowiedz} if podpowiedz else {}),
            "szukano_w_sieci": "tak" if szukaj else "nie",
            "provider": getattr(ctx.llm, "name", "?"),
            "material_znakow": str(len(material)),
            "material_podglad": material[:ZNAKOW_PODGLADU]
            + ("\n\n[…] całość w pliku do pobrania" if len(material) > ZNAKOW_PODGLADU else ""),
            "ustalenia": raport,
        },
    }
