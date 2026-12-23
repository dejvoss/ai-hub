# Komiks, krok 2: reżyser

**Stan: ZBUDOWANE (22.09).**
Krok pierwszy: `apps/comics_script/ARCHITEKTURA.md`.

## Co ma robić

Bierze zaakceptowany odcinek (sceny + dialogi po polsku) i zamienia go na
**prompty obrazowe** — po jednym na scenę — plus decyzje inscenizacyjne:
ujęcie, pora dnia, co jest w kadrze, gdzie zostaje miejsce na dymek.
Nic nie rysuje i nic nie kosztuje poza jednym wywołaniem modelu językowego.

## Dlaczego to osobna apka, a nie część rysowania

W kolorowance prompt powstaje w środku apki rysującej i jest tam na miejscu:
to jeden `STYLE` plus opis sceny. Tutaj prompt jest **decyzją twórczą** —
to on rozstrzyga, czy Rysiek stoi w deszczu, czy w świetle latarni. Decyzje
twórcze w tym hubie mają własny artefakt, żeby dało się je obejrzeć
i poprawić, ZANIM zapłaci się za obrazki. Dokładnie ta sama logika, która
oddzieliła sceny kolorowanki od albumu, tylko o piętro głębiej.

Drugi powód jest praktyczny: **to jest miejsce, w którym dopracowuje się
styl serii.** Wygląd bohatera, kreska, paleta — poprawia się je promptami
w kółko, a każde kółko przez apkę rysującą kosztuje kilkanaście wywołań
modelu obrazowego.

## Przepływ

```
"comic-episode"  ──►  comics_director  ──►  "comic-prompts"  ──►  comics_maker
                          (llm)
```

## Szkic MANIFEST

```python
MANIFEST = {
    "slug": "comics-director",
    "name": "Komiks: reżyser",
    "icon": "🎬",
    "tag": "llm",
    "kind": "task",
    "cost": 1,
    "accepts": ["comic-episode", "scenes", "text"],
    "produces": "comic-prompts",
    "uses": "llm",
    "inputs": [
        {"name": "odcinek", "type": "textarea", "rows": 12, "required": True,
         "fill_from_artifact": "content"},
        {"name": "bohater", "type": "text", "fill_from_artifact": "meta.bohater"},
        {"name": "styl", "type": "select",
         "options": ["manga", "franko-belgijski", "amerykański", "kreskówkowy"]},
        {"name": "marka", "type": "text", "fill_from_artifact": "meta.marka"},
    ],
}
```

`accepts` obejmuje też `scenes` i `text` — żeby dało się wpuścić tu scenariusz
napisany ręcznie albo sceny z kolorowanki. Playground ma pozwalać wchodzić
w środek potoku.

## Decyzje i ich powody

**Prompt jest po angielsku, dialog zostaje po polsku i tu się nie spotykają.**
Model obrazowy dostaje wyłącznie opis kadru — i to opis, który KOŃCZY się
instrukcją `no text, no speech bubbles, no lettering`. Dymki dorysowuje
Pillow w kroku trzecim, bo modele obrazowe piszą tekst źle, a polskie znaki
jeszcze gorzej.

**Każda scena dostaje `proporcje` i `miejsce_na_dymek`.** Odcinek jest
reelem, więc kadry są pionowe (9:16), ale plansza otwierająca albo panorama
bywa inna. To, gdzie zostaje wolne miejsce (góra / dół / lewa / prawa),
jest informacją dla Pillow, a nie prośbą do modelu — prompt o to poprosi,
ale gwarantuje to półprzezroczysty pas pod dymkiem. Jak zawsze tutaj:
**prompt prosi, kod gwarantuje.**

**Opis bohatera jest przepisywany do KAŻDEGO promptu.** Model obrazowy nie
pamięta poprzedniego wywołania. Referencja ze zdjęcia trzyma wygląd mocniej,
ale seria komiksowa zwykle nie ma zdjęcia bohatera — jest rysunkowy. Stąd
druga droga: pierwszy wygenerowany panel serii można zapisać i podawać jako
referencję do kolejnych. Ta sztuczka jest w `comics_maker`, ale to reżyser
musi opisać bohatera na tyle dokładnie, żeby pierwszy panel w ogóle wyszedł.

**Marka nie wchodzi w prompt obrazowy.** Logotyp i hasło dokłada się na
gotowe, w nagłówku/stopce PDF-u i na planszy końcowej. Model poproszony
o wpisanie nazwy firmy w kadr napisze ją z błędem — to ten sam powód,
co przy dymkach.

## Format artefaktu

Jedna scena na linię, jak wszędzie:

```
1. [9:16][dymek: góra] rainy night, RYSIEK (55, tired eyes, grey stubble, worn leather jacket) leaning into the open boot of a taxi, sodium street lamp, wet asphalt reflections, no text
2. [9:16][dymek: dół] close-up of a stained back seat, harsh phone-torch light, no text
```

Poprawianie promptu to poprawianie jednej linii — i o to chodzi.

## Czego świadomie NIE robimy

- **Nie wybieramy modelu obrazowego.** To ustawienie profilu w `config.yaml`
  (`nano-banana` / rodzina Gemini Flash Image na cloudzie, atrapa na demo).
  Reżyser pisze prompt, nie decyduje, kto go wykona.
- **Nie planujemy montażu ani muzyki.** To n8n — patrz granica opisana
  w dokumencie scenarzysty.

## Kolejność budowy

Po warstwie sesji i po `comics_script`. Ta apka jest zwykłym zadaniem
z odpowiedzią strukturalną — najbliżej jej do `yt_seo`, więc jest z całej
trójki najprostsza i najszybsza do napisania.
