# Reklama produktowa, krok 2: kreacje

**Stan: szkic architektury. Kodu jeszcze nie ma.**

Krok pierwszy opisany jest w `apps/ad_concepts/ARCHITEKTURA.md`.

## Co ma robić

Z konceptów i zdjęcia produktu robi gotowe kreacje: tło generowane przez
model, produkt trzymany przez referencję, nagłówek i CTA **dorysowane przez
Pillow**. Wyjście: paczka plików PNG w formatach, które zaznaczył użytkownik,
plus podgląd w treści artefaktu.

## Przepływ

```
"ad-concepts" + zdjęcie produktu  ──►  product_ads  ──►  artefakt "images"
                                          (images)
```

## Szkic MANIFEST

```python
MANIFEST = {
    "slug": "product-ads",
    "name": "Reklama: kreacje",
    "icon": "🖼️",
    "tag": "obrazy",
    "kind": "task",
    "cost": 1,
    "timeout": 1800,
    "accepts": ["ad-concepts"],
    "produces": "images",
    "uses": "images",
    "inputs": [
        {"name": "koncepty", "type": "textarea", "rows": 10, "required": True,
         "fill_from_artifact": "content"},
        {"name": "zdjecie", "type": "file", "accept": "image/*", "required": True},
        {"name": "formaty", "type": "multiselect",
         "label": "Formaty", "options": ["1:1 kwadrat", "9:16 story", "16:9 baner"],
         "default": "1:1 kwadrat"},
    ],
}
```

**Zdjęcie produktu jest tu `required: True`** — i to jest różnica wobec
kolorowanki, gdzie referencja jest nieobowiązkowa. Powód jest rzeczowy,
nie stylistyczny: kolorowanka bez zdjęcia rysuje bohatera z opisu i wychodzi
z tego prawidłowa kolorowanka. Reklama bez zdjęcia produktu rysuje **cudzy
produkt** — przedmiot, którego nikt nie sprzedaje. To nie jest gorszy wynik,
to jest wynik bezużyteczny, więc pole musi być wymagane.

`multiselect` zbiera się w trasie przez `form.getlist()` i skleja przecinkiem
(patrz pułapka w CLAUDE.md) — apka dostaje tekst i sama go rozkłada.

## Decyzje i ich powody

**Tekst na kreacji rysuje Pillow, nie model.** Ta sama decyzja co przy
dymkach komiksu i z tego samego powodu: modele obrazowe piszą tekst źle,
a nagłówek reklamy z literówką jest gorszy niż brak reklamy. Model dostaje
w prompcie `no text, no logos, no watermarks` i rysuje **tło z produktem**;
nagłówek i CTA nakładamy na gotowy obrazek.

To ma drugą, przyjemną konsekwencję: **poprawka tekstu nic nie kosztuje.**
Zmiana nagłówka to ponowne złożenie warstw, a nie ponowne generowanie.
Warto to wykorzystać — obrazy tła zapisywać w artefakcie osobno, żeby dało
się je złożyć ponownie z innym tekstem.

**Jedno generowanie tła na wariant, nie na format.** Ten sam kadr
przeskalowany do trzech proporcji wygląda źle (produkt ucięty), więc tło dla
formatu 9:16 musi powstać osobno — ale dla TEGO SAMEGO wariantu tekstowego.
Liczba wywołań to `warianty × formaty` i użytkownik ma to widzieć w oknie
postępu, zanim zapłaci.

**Bezpieczny margines na tekst.** Prompt prosi o kadr z wolnym miejscem
u góry albo u dołu (`leave the upper third uncluttered`), bo nagłówek
wylądowany na środku produktu psuje i tekst, i zdjęcie. To jest instrukcja
dla modelu, więc **nie da się jej wyegzekwować** — stąd druga warstwa:
Pillow kładzie pod tekstem półprzezroczysty pas. Tak, jak przy każdej innej
rzeczy w tym projekcie: prompt prosi, kod gwarantuje.

## Czego brakuje w `core` (sprawdzone w kodzie)

1. **`aspect_ratio` per wywołanie.** Dziś `AimlImages.generate()` bierze
   proporcje z `config.yaml` (`self.aspect_ratio`, domyślnie `3:4`) i z `kw`
   czyta wyłącznie `model`. **Apka o trzech formatach jest bez tego
   niemożliwa** — nie „trudniejsza", tylko niemożliwa. To ta sama zmiana,
   której potrzebuje `comics_maker`, czyli **drugie realne użycie**: zrób ją
   raz, porządnie, razem z `DummyImages` i testem.
2. **Rysowanie tekstu na obrazku do `core`.** `with_title()` w
   `apps/color_book/pdf.py` to użycie pierwsze, dymki komiksu drugie,
   nagłówek reklamy trzecie. Przy drugim przenosimy do `core/obrazy.py`
   i przepinamy kolorowankę.
3. **Artefakt z wieloma plikami.** `ctx.artifacts.store_bytes()` zapisuje
   jeden plik i tak wygląda dziś cały magazyn. Kreacji jest kilka do
   kilkunastu. Najtańsze wyjście, które NIE rusza `core`: spakować je
   w jeden ZIP i to zapisać, a podgląd pokazać w treści. Zmianę magazynu
   na wiele plików rób dopiero, gdy ten wybieg okaże się realnie za ciasny.

## Czego świadomie NIE robimy

- **Nie wstawiamy logo klienta.** Kompozycja z logotypem to praca dla
  narzędzia graficznego, a nie dla apki liczącej promptami.
- **Nie obiecujemy zgodności z wymogami platform reklamowych** (limity
  tekstu na obrazku, formaty wymagane przez Meta czy Google). To się zmienia
  częściej niż ten kod i lepiej, żeby człowiek sprawdził.

## Kolejność budowy

1. `aspect_ratio` per wywołanie w `core/providers/images.py` + test.
2. `ad_concepts` w całości.
3. Ta apka: najpierw jeden format i jeden wariant (czyli kolorowanka
   z innym promptem — wiadomo, że działa), potem nakładanie tekstu,
   na końcu wiele formatów i pakowanie do ZIP-a.
