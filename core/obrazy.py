"""Rysowanie tekstu na obrazku i składanie stron PDF.

Do `core` trafiło przy DRUGIM realnym użyciu, nie przy pierwszym przeczuciu:
najpierw robiła to kolorowanka (tytuł strony), potem doszły dymki komiksu
i plansza końcowa z marką. Trzecim odbiorcą będzie nagłówek reklamy.

Dlaczego tekst rysuje program, a nie model obrazowy: modele piszą tekst źle -
literówki, zlepki, polskie znaki zamienione na cokolwiek. Dymek z błędem psuje
cały panel, a poprawka tekstu wymagałaby wtedy ponownego generowania obrazka.
Tak - kosztuje tyle, co złożenie warstw.
"""
from __future__ import annotations

from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

# A4 przy 300 DPI - w takiej rozdzielczości drukarka nie robi z linii papki.
A4 = (2480, 3508)

# Czcionka z pakietu fonts-dejavu-core (instalują ją oba obrazy dockerowe).
# Poza kontenerem może jej nie być, więc jest zejście na wbudowaną.
SCIEZKI_CZCIONEK = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf",
]


def czcionka(rozmiar: int):
    for sciezka in SCIEZKI_CZCIONEK:
        if Path(sciezka).exists():
            return ImageFont.truetype(sciezka, rozmiar)
    # Wbudowana czcionka nie skaluje się, ale lepszy mały podpis niż wyjątek
    # w środku zadania, za które użytkownik już zapłacił próbą.
    return ImageFont.load_default()


def _zawin(rysunek, tekst: str, font, maks_szerokosc: int) -> list[str]:
    linie, biezaca = [], ""
    for slowo in tekst.split():
        proba = f"{biezaca} {slowo}".strip()
        szer = rysunek.textbbox((0, 0), proba, font=font)[2]
        if szer <= maks_szerokosc or not biezaca:
            biezaca = proba
        else:
            linie.append(biezaca)
            biezaca = slowo
    if biezaca:
        linie.append(biezaca)
    return linie


def tytul_na_gorze(obraz: Image.Image, tytul: str) -> Image.Image:
    """Napis u góry, zmniejszany aż się zmieści. Biała litera z czarnym
    konturem jest czytelna i na białym tle, i na kresce rysunku."""
    if not tytul:
        return obraz
    rysunek = ImageDraw.Draw(obraz)

    rozmiar = max(12, int(obraz.height / 10))
    font = czcionka(rozmiar)
    while True:
        szer = rysunek.textbbox((0, 0), tytul, font=font)[2]
        if szer <= obraz.width * 0.9 or rozmiar <= 10:
            break
        rozmiar -= 2
        font = czcionka(rozmiar)

    rysunek.text(
        ((obraz.width - szer) // 2, 20), tytul, fill="white", font=font,
        stroke_width=max(1, rozmiar // 15), stroke_fill="black",
    )
    return obraz


def pas_tekstu(obraz: Image.Image, tekst: str, gdzie: str = "góra") -> Image.Image:
    """Tekst na półprzezroczystym pasie, u góry albo u dołu kadru.

    Jedna funkcja, bo to jedna rzecz: w komiksie jest dymkiem z dialogiem,
    w reklamie nagłówkiem albo wezwaniem do działania. Nazwa mówi, CO to
    robi, a nie do czego akurat służy.

    Pas jest tu dlatego, że promptu nie da się wyegzekwować: model PROSZONY
    o wolne miejsce u góry czasem je zostawia, a czasem nie. Prompt prosi,
    kod gwarantuje - tekst na pasie jest czytelny nawet na gęstym rysunku.
    """
    if not tekst:
        return obraz
    obraz = obraz.convert("RGB")
    rysunek = ImageDraw.Draw(obraz)

    margines = max(12, obraz.width // 40)
    font = czcionka(max(14, obraz.width // 26))
    linie = _zawin(rysunek, tekst, font, obraz.width - 4 * margines)
    wysokosc_linii = rysunek.textbbox((0, 0), "Ag", font=font)[3] + 6
    wysokosc = wysokosc_linii * len(linie) + 2 * margines

    gora = margines if gdzie != "dół" else obraz.height - wysokosc - margines
    pas = Image.new("RGBA", (obraz.width - 2 * margines, wysokosc), (255, 255, 255, 225))
    obraz.paste(pas, (margines, max(0, gora)), pas)

    y = max(0, gora) + margines
    for linia in linie:
        rysunek.text((2 * margines, y), linia, fill="black", font=font)
        y += wysokosc_linii
    return obraz


def plansza(tekst: str, rozmiar: tuple[int, int], podpis: str = "") -> Image.Image:
    """Plansza końcowa: to JEDYNE miejsce, w którym pojawia się marka.

    W kadrach jej nie ma świadomie - odcinek kończący się „i wtedy zadzwonił
    do nas" jest reklamą, a reklam się nie subskrybuje. Kropki łączy dopiero
    ta plansza.
    """
    obraz = Image.new("RGB", rozmiar, "white")
    rysunek = ImageDraw.Draw(obraz)
    font = czcionka(max(20, rozmiar[0] // 14))
    linie = _zawin(rysunek, tekst, font, int(rozmiar[0] * 0.8))
    wysokosc_linii = rysunek.textbbox((0, 0), "Ag", font=font)[3] + 8

    y = (rozmiar[1] - wysokosc_linii * len(linie)) // 2
    for linia in linie:
        szer = rysunek.textbbox((0, 0), linia, font=font)[2]
        rysunek.text(((rozmiar[0] - szer) // 2, y), linia, fill="black", font=font)
        y += wysokosc_linii

    if podpis:
        maly = czcionka(max(14, rozmiar[0] // 30))
        szer = rysunek.textbbox((0, 0), podpis, font=maly)[2]
        rysunek.text(((rozmiar[0] - szer) // 2, y + wysokosc_linii), podpis,
                     fill="black", font=maly)
    return obraz


def do_pdf(obrazy: list[Image.Image], szare: bool = True) -> bytes:
    """Strony A4 gotowe do druku. `szare` dla kolorowanki, kolor dla komiksu."""
    strony = []
    for obraz in obrazy:
        kopia = obraz.convert("L") if szare else obraz.convert("RGB")
        kopia.thumbnail(A4, Image.Resampling.LANCZOS)
        strona = Image.new(kopia.mode, A4, 255 if szare else (255, 255, 255))
        strona.paste(kopia, ((A4[0] - kopia.width) // 2, (A4[1] - kopia.height) // 2))
        strony.append(strona.convert("RGB"))

    buf = BytesIO()
    strony[0].save(buf, format="PDF", save_all=True, append_images=strony[1:],
                   resolution=300.0)
    return buf.getvalue()
