"""Anonimizator - zasłania w tekście dane osobowe (imiona, telefony, email,
adresy, nazwy firm). Przydaje się przy pokazywaniu komuś wiadomości
z WhatsAppa, maila albo transkryptu rozmowy - bez skanowania palcem po tekście
w poszukiwaniu numerów do zamazania.

Dwie fazy, w tej kolejności:

1. REGEX (po stronie kodu) - deterministyczne wzorce, których LLM nie musi
   dotykać: telefony, emaile, URL-e. To są rzeczy dokładnie opisane znakami,
   więc regex ma tu rację bytu: trafia 100% i kosztuje zero tokenów.
2. MODEL (po regeksie) - reszta, której regex nie opisze: imiona, nazwy firm,
   adresy pocztowe, dziwne formaty, których fazie pierwszej umknęły. Model
   dostaje tekst JUŻ po regeksie, więc nie da się nabrać, że „123-456-789"
   to „numer identyfikacyjny" - widzi już [TELEFON_1] i wie, że to załatwione.

Wzorzec, który łączy obie fazy: MODEL WSKAZUJE, KOD PODSTAWIA. Z profilu
firmy z cytatami - model potrafi dopowiedzieć sobie „jakieś imię z kontekstu"
i podać je jako daną osobową, więc przed podmianą kod sprawdza, że każda
wskazana encja NAPRAWDĘ występuje w tekście. Zmyślona nie trafia do podmiany
i widnieje w tabeli jako POMINIĘTA - widać od razu, że się model gorączkował.

Placeholder: [OSOBA_1], [TELEFON_1], [EMAIL_1]... - numerowanie per rodzaj,
w kolejności przetwarzania. Faza regeksu zaczyna od 1, faza modelu kontynuuje:
jeśli regex trafił dwa telefony, kolejny znaleziony przez model dostanie
[TELEFON_3]. Ten sam zapis dostaje ten sam numer, bo w jednej wiadomości
„Jan Kowalski" to zawsze ten sam człowiek. Odmieniona forma imienia
(„Janek" vs „Janka") to w kodzie dwa różne zapisy - program nie wie,
że to jedna osoba, więc obie wchodzą z osobnym numerem. Tabela pod wynikiem
pokazuje to wprost, do poprawienia okiem.
"""
from __future__ import annotations

import re

from apps.anonimizator.prompts import SYSTEM, build
from apps.anonimizator.schema import ETYKIETY, Encja, Plan, Rodzaj

MANIFEST = {
    "slug": "anonimizator",
    "name": "Anonimizator",
    "description": "Zasłania w tekście imiona, numery telefonów, emaile, adresy "
                   "i nazwy firm — żeby można było pokazać wiadomość komuś innemu.",
    "icon": "🫥",
    "tag": "llm",
    "kind": "task",
    "cost": 1,
    # Przyjmuje artefakt tekstowy z dowolnej apki tekstowej - najczęściej
    # transkrypt rozmowy telefonicznej, który najpierw lądował u klienta,
    # a zasłonięty może trafić np. do copywritera bez niepokoju o dane.
    "accepts": ["text", "transcript"],
    "produces": "text",
    "uses": "llm",
    "inputs": [
        {
            "name": "tekst",
            "type": "textarea",
            "label": "Tekst do anonimizacji",
            "rows": 12,
            "required": True,
            "placeholder": "Wklej tu wiadomość z WhatsAppa, email albo transkrypt.",
            "fill_from_artifact": "content",
        },
    ],
}


# Wzorce regex uruchamiane W TEJ kolejności. Email przed telefonem, bo e-mail
# zawiera cyfry (dziennikarz1990@...) i regex telefoniczny potrafiłby się
# o niego potknąć. Po zasłonięciu maila zostaje tylko czysty telefon.
WZORCE_REGEX: list[tuple[Rodzaj, re.Pattern[str]]] = [
    # Email w standardowej postaci. `\b` na końcu odcina kropkę ze zdania.
    (Rodzaj.EMAIL,
     re.compile(r"\b[\w.+\-]+@[\w\-]+(?:\.[\w\-]+)+\b")),

    # Numer telefonu w postaci z nawiasem: (22) 123-45-67, (prefix) numer.
    # Prefiks dwu- lub trzycyfrowy w nawiasie, potem 7-8 cyfr z opcjonalnymi
    # spacjami/myślnikami. Osobny wzór, bo główny regex niżej zaczyna się od
    # `\+?\d` i nie trafi `(`.
    (Rodzaj.TELEFON,
     re.compile(r"\(\d{2,3}\)\s*\d{3}[\s\-]?\d{2,3}[\s\-]?\d{2,3}")),

    # Numer telefonu: co najmniej 9 cyfr z opcjonalnymi spacjami/myślnikami,
    # opcjonalnym `+` na początku. `(?<!\w)` i `(?!\w)` chronią przed łapaniem
    # w środku dłuższego słowa cyfrowego (np. w kodzie referencyjnym).
    # Dziewięć cyfr to minimum rozsądne dla PL - krótsza sekwencja jest datą
    # albo numerem porządkowym. Górny limit 14 cyfr odcina identyfikatory
    # i numery referencyjne, które bywają dłuższe.
    (Rodzaj.TELEFON,
     re.compile(r"(?<!\w)\+?\d(?:[\s\-]?\d){8,13}(?!\w)")),

    # URL idzie do rodzaju INNE. To nie jest ściśle dana osobowa, ale link
    # do blogu albo profilu w sieci społecznościowej bywa bardziej mówiący
    # niż imię - wolimy go zasłonić i pozwolić użytkownikowi odblokować
    # ręcznie, niż zostawić go w wiadomości, którą ktoś potem opublikuje.
    (Rodzaj.INNE,
     re.compile(r"https?://[^\s<>()\[\]]+|www\.[\w\-]+(?:\.[\w\-]+)+[^\s<>()\[\]]*")),
]


# Placeholder w postaci [COŚ_LICZBA]. Tej samej formy używamy sami w podmianie,
# więc jeśli model mimo zakazu wskaże ją jako „oryginał", poznajemy ją tym
# samym wyrażeniem.
RE_PLACEHOLDER = re.compile(r"\[[A-Z]+_\d+\]")


def _faza_regex(tekst: str) -> tuple[str, dict[Rodzaj, int], list[dict]]:
    """Podstawia placeholdery dla danych łatwych do opisania regexem.

    Robi to PRZED modelem, bo:
    - deterministyczne wzorce (telefon, email, URL) są sprawą regexu, nie LLM-a;
    - model po regeksie zobaczy już zasłonięty tekst i nie da się nabrać,
      że „123-456-789" to „numer identyfikacyjny" albo coś innego;
    - zmniejsza liczbę encji, które model musi trzymać w kontekście;
    - łapie przypadki, które model omija (długi numer bez separatorów).

    Zwraca: tekst zastąpiony, licznik per rodzaj (zaczynak dalszego numerowania
    dla modelu), tabela zastąpień.
    """
    licznik: dict[Rodzaj, int] = {r: 0 for r in Rodzaj}
    tabela: list[dict] = []
    wynik = tekst

    for rodzaj, wzor in WZORCE_REGEX:
        # Zbieramy unikalne trafienia w kolejności występowania. Ten sam zapis
        # (np. ten sam email powtórzony dwa razy) dostaje jeden placeholder.
        kolejnosc: list[str] = []
        widziane: dict[str, str] = {}
        for m in wzor.finditer(wynik):
            original = m.group(0)
            if original in widziane:
                continue
            licznik[rodzaj] += 1
            placeholder = f"[{ETYKIETY[rodzaj]}_{licznik[rodzaj]}]"
            widziane[original] = placeholder
            kolejnosc.append(original)
            tabela.append({
                "original": original,
                "rodzaj": rodzaj.value,
                "placeholder": placeholder,
                "status": "zastapiona (regex)",
            })
        # Podmieniamy dopiero PO zebraniu wszystkich trafień. Gdybyśmy
        # zamieniali od razu w pętli finditer, kolejne iteracje szukałyby
        # na tekście już częściowo zasłoniętym - a `[EMAIL_1]` zawiera cyfrę,
        # więc regex telefoniczny mógłby ją złapać.
        for original in kolejnosc:
            wynik = wynik.replace(original, widziane[original])

    return wynik, licznik, tabela


def _czy_placeholder(s: str) -> bool:
    """Czy ten ciąg to już nasz placeholder - [TELEFON_1] itp. Model mimo
    jasnej instrukcji potrafi je wskazać jako „oryginał"; odfiltrowujemy."""
    return bool(RE_PLACEHOLDER.fullmatch(s.strip()))


def _faza_model(tekst_po_regexie: str, encje: list[Encja],
                licznik: dict[Rodzaj, int]) -> tuple[str, list[dict]]:
    """Podstawia placeholdery dla encji wskazanych przez model.

    Model dostał tekst PO regeksie, więc widzi już [TELEFON_1] itd. Ma
    wskazać resztę: imiona, firmy, adresy, a także telefony/emaile/URL-e,
    których regex nie złapał (np. telefon zapisany słownie albo email
    w nietypowej formie).

    Numerowanie telefonów/emaili/URL-i KONTYNUUJE licznik regeksu - jeśli
    regex zrobił [TELEFON_2], model-znaleziony telefon dostanie [TELEFON_3].
    Osoby, firmy i adresy regex nie dotyka, więc dla nich numerowanie
    startuje od 1.
    """
    przypisane: dict[tuple[str, Rodzaj], str] = {}
    tabela: list[dict] = []
    wynik = tekst_po_regexie

    # Podmiana po dłuższych pierwsza, inaczej „Jan" trafiłby wcześniej niż
    # „Jan Kowalski" i zostawiłby „[OSOBA_1] Kowalski". `str.replace` jest
    # dosłowny, więc kolejność jest tu jedynym zabezpieczeniem całych fraz.
    for encja in sorted(encje, key=lambda e: len(e.original), reverse=True):
        original = encja.original.strip()
        if not original:
            continue
        # Model wskazał nasze własne oznakowanie jako „oryginał" - ignorujemy.
        if _czy_placeholder(original):
            tabela.append({
                "original": original,
                "rodzaj": encja.rodzaj.value,
                "placeholder": "",
                "status": "pominieta - to juz placeholder",
            })
            continue
        klucz = (original, encja.rodzaj)
        if klucz in przypisane:
            # Duplikat - placeholder już przypisany, osobny wiersz tabeli
            # tylko zaśmieca wynik. Powtórzenie w tekście i tak jest zamienione,
            # bo str.replace zamienia WSZYSTKIE wystąpienia.
            continue

        if original not in wynik:
            # Weryfikacja: model potrafi zgadnąć imię z kontekstu i podać je
            # jako daną do zasłonięcia, nawet jeśli literalnie w tekście
            # go nie ma. Bez tej gałęzi apka „zasłaniałaby" fantomy.
            tabela.append({
                "original": original,
                "rodzaj": encja.rodzaj.value,
                "placeholder": "",
                "status": "pominieta - nie ma jej w tekscie",
            })
            continue

        licznik[encja.rodzaj] += 1
        placeholder = f"[{ETYKIETY[encja.rodzaj]}_{licznik[encja.rodzaj]}]"
        przypisane[klucz] = placeholder
        wynik = wynik.replace(original, placeholder)
        tabela.append({
            "original": original,
            "rodzaj": encja.rodzaj.value,
            "placeholder": placeholder,
            "status": "zastapiona (model)",
        })

    return wynik, tabela


def _tabela_md(tabela: list[dict]) -> str:
    """Tabela zastąpień jako Markdown - widać, co się zasłoniło i czego nie."""
    if not tabela:
        return "Nie znaleziono danych osobowych do zasłonięcia."
    linie = [
        "| placeholder | rodzaj | oryginał | status |",
        "|---|---|---|---|",
    ]
    for w in tabela:
        linie.append(
            f"| `{w['placeholder'] or '—'}` "
            f"| {w['rodzaj']} "
            f"| `{w['original']}` "
            f"| {w['status']} |"
        )
    return "\n".join(linie)


# Przypomnienie dla modelu w fazie drugiej. Doklejamy je do SYSTEM, żeby
# model nie wskazywał naszych placeholderów jako „oryginałów".
PRZYPOMNIENIE_PO_REGEXIE = (
    "\n\n"
    "Tekst przeszedł już automatyczne czyszczenie. Niektóre dane są zasłonięte "
    "etykietami w nawiasach kwadratowych: [TELEFON_1], [EMAIL_1], [OSOBA_1] itp. "
    "Tych etykiet NIE WPISUJ jako oryginałów — to już jest zasłonięte. "
    "Wskaż tylko to, co jeszcze NIE jest zasłonięte: imiona, nazwy firm, "
    "adresy pocztowe, a także numery i maile, które pierwsza faza mogła przeoczyć "
    "(np. zapisane słownie albo w nietypowym formacie)."
)


def run(ctx, inputs: dict) -> dict:
    tekst = (inputs.get("tekst") or "").strip()
    if not tekst:
        raise ValueError("Wklej tekst do anonimizacji.")

    # Widać, o co pytamy - tak samo jak w kolorowance scen i profilu firmy.
    # To okno postępu, w którym człowiek siedzi i czeka, więc warto pokazać
    # instrukcję i próbkę materiału.
    ctx.emit(f"--- instrukcja ---\n{SYSTEM.strip()}\n\n")
    probka = tekst[:600] + ("…" if len(tekst) > 600 else "")
    ctx.emit(f"--- tekst ({len(tekst)} znaków) ---\n{probka}\n\n")

    # Faza 1: regex.
    ctx.progress(0.2, "zasłaniam telefony, emaile i URL-e regexem")
    po_regexie, licznik, tabela_regex = _faza_regex(tekst)
    z_regexu = len(tabela_regex)
    ctx.emit(f"--- po fazie regex ({z_regexu} zastąpień) ---\n")
    for w in tabela_regex:
        ctx.emit(f"  {w['placeholder']} ← {w['original']}\n")
    ctx.emit("\n")

    # Faza 2: model na tekście PO regeksie, z przypomnieniem o placeholderach.
    ctx.progress(0.5, "pytam model o resztę: imiona, firmy, adresy")
    system_po_regexie = SYSTEM + PRZYPOMNIENIE_PO_REGEXIE
    plan = ctx.llm.structured(build(po_regexie), schema=Plan, system=system_po_regexie)

    ctx.progress(0.85, f"zasłaniam {len(plan.encje)} wskazań od modelu")
    po_modelu, tabela_model = _faza_model(po_regexie, plan.encje, licznik)

    tabela = tabela_regex + tabela_model
    tabela_md = _tabela_md(tabela)
    ctx.emit(f"--- wszystkie zastąpienia ---\n{tabela_md}\n")
    ctx.progress(1.0, "gotowe")

    zastapione = sum(1 for w in tabela if w["status"].startswith("zastapiona"))
    pominiete = len(tabela) - zastapione
    z_modelu = sum(1 for w in tabela if w["status"] == "zastapiona (model)")

    meta = {
        "zastapione": str(zastapione),
        "z_regexu": str(z_regexu),
        "z_modelu": str(z_modelu),
        "znakow_wejscie": str(len(tekst)),
        "znakow_wyjscie": str(len(po_modelu)),
        "provider": getattr(ctx.llm, "name", "?"),
        "tabela_zastapien": tabela_md,
    }
    if pominiete:
        # Dwie liczby, obie istotne. „10 zasłonięć" przy 5 pominiętych
        # wygląda jak gotowy wynik, a nie jest - trzeba na to spojrzeć okiem.
        meta["pominiete_jako_zgadywanie"] = str(pominiete)

    return {
        "type": "text",
        "title": f"Anonimizacja - {zastapione} zasłonięć",
        # Sam zasłonięty tekst. Bez tabeli - tabela chainowana do następnej
        # apki (np. copywritera) zamieniłaby się w dziwną ramkę w środku
        # tekstu wejściowego. Tabela siedzi w meta, widać ją pod wynikiem.
        "content": po_modelu,
        "meta": meta,
    }
