# Reklama produktowa, krok 1: koncepty

**Stan: szkic architektury. Kodu jeszcze nie ma.**

## Co ma robić

Z opisu produktu i odbiorcy układa kilka **wariantów reklamy**: nagłówek,
tekst, wezwanie do działania (CTA) i opis wizualu. Nic nie rysuje.

## Dlaczego to osobna apka od rysowania

Ten sam powód co wszędzie w hubie: krok tani przed krokiem drogim, a między
nimi artefakt do obejrzenia i poprawienia. Przy reklamie dochodzi drugi,
mocniejszy: **warianty są po to, żeby wybrać jeden.** Renderowanie pięciu
kreacji, z których cztery idą do kosza, to płacenie za podjęcie decyzji,
którą i tak podejmuje człowiek patrząc na tekst.

## Dlaczego to nie jest copywriter

Copywriter pisze tekst dla człowieka do przeczytania. Ta apka pisze
**brief dla drugiej maszyny**: pole „wizual" jest instrukcją dla modelu
obrazowego, po angielsku, i ma mówić o kadrze, świetle i tle, a nie
o zaletach produktu. To inne zadanie, inny schemat i inny prompt.

Za to `accepts: ["text"]` sprawia, że wynik copywritera można tu wstawić
jako punkt wyjścia — i o to chodzi w łańcuchu artefaktów.

## Skąd bierze fakty o firmie

Z `apps/company_profile/` — **zbudowanej apki**, która ze strony i notatek
wyciąga osiem pól, każde z cytatem. Cztery z nich są tu gotowym wejściem:
`co_sprzedaje`, `kto_klient`, `jaki_problem` i `jak_wyglada_rozwiazanie`
(ten ostatni to brief wizualny prawie gotowy). `czego_nie_wolno` decyduje,
czego reklama nie obiecuje.

To jest ten drugi realny użytkownik, dla którego profil firmy jest osobną
apką, a nie fazą komiksu.

## Co dzieli ze scenarzystą komiksu — i co NIE

Pytanie z rozmowy brzmiało: czy scenarzysta z komiksu nadałby się także tutaj.
Odpowiedź: **nadaje się mechanizm, nie apka.**

Wspólne są dwie rzeczy i obie należą do `core`, nie do żadnej z apek:

1. **Wywiad, czyli sesja.** Agent, który zadaje pytania, pamięta odpowiedzi
   i dopiero potem coś produkuje. Komiks potrzebuje tego na pewno; reklamy
   skorzystają, bo „do kogo mówimy" i „co ten produkt naprawdę załatwia" to
   pytania, których jedno pole w formularzu nie obejmie. Trzecim odbiorcą
   jest trener NVC z listy niedokończonych. Trzy użycia to nie jest
   abstrakcja na zapas.
2. **Marka użytkownika w pamięci.** Nazwa, kolory, hasło, ton, czego nie
   wolno obiecywać. Komiks wkłada to w stopkę i planszę końcową, reklama
   w nagłówek i w ton tekstu. Zbierane raz, pamiętane per osoba — i to jest
   ta sama zmiana w `core/pamiec.py` (oś użytkownika), którą opisuje
   `apps/comics_script/ARCHITEKTURA.md`.

Wspólny NIE jest schemat wyniku. Odcinek komiksu i koncept reklamy nie mają
ze sobą nic poza tym, że oba są tekstem. Próba zrobienia jednej apki „od
pomysłów" skończyłaby się schematem, w którym połowa pól jest pusta zależnie
od trybu — czyli dwiema apkami udającymi jedną.

**Wniosek praktyczny:** tę apkę można zbudować najpierw jako zwykłe zadanie
(formularz → warianty), a zamienić na sesję dopiero wtedy, gdy warstwa sesji
powstanie dla komiksu i okaże się, że wywiad daje tu lepsze koncepty niż
formularz. Kolejność jest ważna: **nie czekamy z reklamami na sesje.**

## Przepływ

```
opis produktu (albo artefakt "text")  ──►  ad_concepts  ──►  "ad-concepts"  ──►  product_ads
                                              (llm)                              (images)
```

## Szkic MANIFEST

```python
MANIFEST = {
    "slug": "ad-concepts",
    "name": "Reklama: koncepty",
    "icon": "💡",
    "tag": "llm",
    "kind": "task",
    "cost": 1,
    "accepts": ["company-profile", "text"],
    "produces": "ad-concepts",
    "uses": "llm",
    "inputs": [
        {"name": "produkt", "type": "textarea", "rows": 6, "required": True,
         "fill_from_artifact": "content"},
        {"name": "odbiorca", "type": "text",
         "label": "Do kogo mówimy (np. rodzice dzieci 3-6 lat)"},
        {"name": "ton", "type": "select",
         "options": ["rzeczowy", "ciepły", "żartobliwy", "prestiżowy"]},
        {"name": "wariantow", "type": "select", "options": [3, 5]},
    ],
}
```

## Format artefaktu

Jedna linia = jeden wariant, cztery pola rozdzielone kreską — ten sam
kształt, co „Tytuł | opis" w kolorowance, z tego samego powodu: człowiek
ma to poprawiać w polu tekstowym, a druga apka rozłożyć bez parsera.

```
Nagłówek | Tekst pod nagłówkiem | CTA | visual brief in English
```

Przykład:

```
Cisza, której szukałeś | Trzy tryby pracy, żaden nie budzi dziecka | Zobacz model | product on a nightstand at dawn, soft window light, shallow depth of field, calm bedroom
```

Zasady:

- **Trzy pierwsze pola po polsku, czwarte po angielsku.** Pierwsze trzy
  zobaczy klient, czwarte przeczyta model obrazowy.
- **Nagłówek i CTA mają twarde limity znaków w schemacie** (nagłówek ~40,
  CTA ~20). Nie dlatego, że tak ładniej: te napisy **dorysowuje Pillow**
  na gotowym obrazku i dłuższy nie zmieści się w kreacji 1:1. Ograniczenie
  znane z góry należy do typu, nie do listy niespodzianek.
- **Wizual opisuje KADR, nie produkt.** Produkt przyjdzie ze zdjęcia
  referencyjnego w kroku drugim. Prompt ma to mówić wprost, bo model
  zostawiony sam sobie opisuje zalety zamiast światła.
- **Linia bez kompletu kresek nie wywraca zadania** — brakujące pola
  zostają puste, jak w `parse_scenes()`.

## Czego świadomie NIE robimy

- **Nie obiecujemy zgodności z prawem reklamy.** Apka układa propozycje,
  nie orzeka, czy wolno napisać „najlepszy na rynku". To zostaje przy
  człowieku i ma być powiedziane w opisie apki, a nie przemilczane.
- **Nie generujemy tu żadnych obrazków** — nawet podglądowych. Cała wartość
  tego kroku polega na tym, że jest darmowy.

## Kolejność budowy

1. Ta apka razem z testami.
2. Potem `product_ads` — patrz `apps/product_ads/ARCHITEKTURA.md`.

`__init__.py` dokładamy dopiero razem z `app.py`.
