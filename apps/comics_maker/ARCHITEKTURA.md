# Komiks, krok 3: panele, dymki, PDF

**Stan: ZBUDOWANE (22.09).**

Kroki wcześniejsze: `apps/comics_script/` (scenarzysta, sesja) i
`apps/comics_director/` (reżyser, prompty). Granica z n8n opisana jest
w dokumencie scenarzysty — **montaż MP4, muzyka i głosy dzieją się poza
hubem** i ta apka o nich nie wie.

## Co ma robić

Z promptów reżysera rysuje panele, dorysowuje dymki z dialogiem, dokłada
markę i wydaje **dwie rzeczy naraz**:

- **panele jako osobne PNG-i** — bo n8n potrzebuje pojedynczych klatek,
  żeby zmontować z nich reela;
- **PDF odcinka** — bo to jest wersja, którą ogląda i akceptuje człowiek,
  a przy okazji nadaje się do druku.

„Może też obrazki, nie wiem" z rozmowy rozstrzyga się więc tak: **jedno
i drugie, bo służą dwóm różnym odbiorcom.** PDF człowiekowi, PNG-i maszynie.

## Przepływ

```
"comic-prompts"  ──►  comics_maker  ──►  artefakt: ZIP z panelami + PDF
                         (images)              ↓
                                          [n8n] głosy, muzyka, montaż MP4
```

## Szkic MANIFEST

```python
MANIFEST = {
    "slug": "comics-maker",
    "name": "Komiks: panele i PDF",
    "icon": "💥",
    "tag": "obrazy",
    "kind": "task",
    "cost": 1,
    "timeout": 1800,
    "accepts": ["comic-prompts"],
    "produces": "comic-pages",
    "uses": "images",
    "inputs": [
        {"name": "prompty", "type": "textarea", "rows": 14, "required": True,
         "fill_from_artifact": "content"},
        {"name": "dialogi", "type": "textarea", "rows": 10,
         "label": "Dialogi (z odcinka) - puste = panele bez dymków"},
        {"name": "referencja", "type": "file", "accept": "image/*",
         "label": "Wygląd bohatera (opcjonalnie - np. panel z poprzedniego odcinka)"},
        {"name": "marka", "type": "text", "fill_from_artifact": "meta.marka"},
    ],
}
```

## Decyzje i ich powody

**Panel po panelu, nigdy cała strona naraz.** Model poproszony o stronę
z czterema kadrami zwraca cztery kadry w jednym obrazku — i wtedy nie da się
ani powtórzyć jednego nieudanego, ani wstawić dymka w konkretne miejsce, ani
policzyć kosztu. To ten sam wybór, co strona po stronie w kolorowance:
jedna porażka nie zabiera reszty, która już kosztowała.

**Dymki rysuje Pillow, nie model.** Najważniejsza różnica wobec kolorowanki.
Prompt kończy się `no text`, a kwestię wkładamy sami, na półprzezroczystym
pasie, w miejscu, które wskazał reżyser (`[dymek: góra]`). Modele obrazowe
piszą tekst źle, polskie znaki jeszcze gorzej, a dymek z literówką psuje
cały panel. `apps/color_book/pdf.py::with_title()` robi już ten manewr dla
tytułu strony i **to jest drugie użycie tej samej rzeczy** — czyli moment,
w którym rysowanie tekstu na obrazku przenosi się do `core/obrazy.py`,
a kolorowanka się na nie przepina. Zgodnie z regułą: drugie realne użycie,
nie pierwsze przeczucie.

**Pierwszy panel serii może zostać referencją dla następnych.** Bohater
komiksowy jest rysunkowy, więc zdjęcia zwykle nie ma. Wyjście: wygenerować
pierwszy panel, zapisać go i podawać jako `reference` do kolejnych scen —
i do kolejnych ODCINKÓW, przez pole w formularzu. Tanie, bo nie wymaga
niczego nowego w `core`: provider już przyjmuje referencję.

**Panele są pionowe (9:16), bo to reel.** I tu jest rzecz, której `core`
dziś nie umie — patrz niżej.

**Marka wchodzi na gotowe.** Nagłówek i stopka w PDF-ie, plansza końcowa
jako osobny PNG dla n8n. Nigdy w prompcie obrazowym.

## Czego brakuje w `core` (sprawdzone w kodzie)

1. **`aspect_ratio` per wywołanie.** `AimlImages.generate()` czyta z `kw`
   wyłącznie `model`; proporcje bierze z `self.aspect_ratio` ustawionego
   z `config.yaml` (domyślnie `3:4`, czyli strona kolorowanki). Komiks
   potrzebuje 9:16, a plansza otwierająca bywa inna — **bez tej zmiany apki
   nie da się napisać porządnie.** Dotyczy też `DummyImages`, żeby profil
   `demo` rysował atrapy we właściwym kształcie. Ta sama zmiana jest
   potrzebna reklamom (`apps/product_ads/`), czyli **drugie realne użycie** —
   robimy ją raz i z testem.
2. **Rysowanie tekstu na obrazku do `core/obrazy.py`** — patrz wyżej.
3. **Artefakt z wieloma plikami.** `ctx.artifacts.store_bytes()` zapisuje
   jeden plik. Tu plików jest kilkanaście (panele + plansza + PDF).
   Najtańsze wyjście, które NIE rusza magazynu: spakować w ZIP i zapisać
   jego. Reklamy mają ten sam problem z tego samego powodu — jeśli okaże
   się, że ZIP uwiera w obu, to dopiero wtedy magazyn na wiele plików.

## Co pokazujemy pod spodem

Jak w kolorowance po zmianie z 15.09: każdy prompt przez `ctx.emit()` na
żywo, komplet promptów **w treści wyniku**, plus który panel wypadł
i dlaczego. Okno postępu ginie razem z zadaniem, a do promptów wraca się
po godzinach.

## Czego świadomie NIE robimy

- **Żadnego montażu, muzyki ani głosu.** MP4 składa n8n. Montaż wymagałby
  ffmpeg w obrazie, a głos i muzyka — dwóch nowych rodzin providerów
  obsługujących po jednej apce.
- **Nie odznaczamy paneli po wygenerowaniu.** Nieudany wypada sam i jest
  wypisany w szczegółach — decyzja z kolorowanki, bez zmian.
- **Nie robimy edytora układu strony.** Reel to jedna klatka na scenę.
  Układ wielopanelowy ma sens dopiero dla wersji drukowanej i dokładamy go,
  jeśli okaże się realnie potrzebny.

## Kolejność budowy

1. `aspect_ratio` per wywołanie w `core` + test.
2. Panele bez dymków — czyli kolorowanka z innym promptem i innymi
   proporcjami, o której wiadomo, że działa.
3. Dymki razem z przeniesieniem rysowania tekstu do `core`.
4. PDF z marką i plansza końcowa, na końcu pakowanie do ZIP-a.
