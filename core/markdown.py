"""Markdown → HTML: mały podzbiór, ten, którym faktycznie mówią apki.

Dlaczego nie biblioteka: pełny markdown przyjmuje surowy HTML, a treść, którą
tu renderujemy, POCHODZI Z INTERNETU - tytuły stron i fragmenty znalezione
przez asystenta badawczego pisze ktoś obcy. Renderer, który przepuszcza `<script>`,
zamienia cudzą stronę w kod wykonywany w przeglądarce użytkownika huba.

Kolejność jest tu zabezpieczeniem, nie szczegółem: NAJPIERW uciekamy wszystkie
znaki specjalne, dopiero POTEM dokładamy własne znaczniki. Po ucieczce w tekście
nie ma już ani jednego `<`, więc nic, co przyszło z zewnątrz, nie może stać się
elementem HTML. Cokolwiek dopiszesz niżej - rób to po `escape()`, nie przed.

Obsługiwane: nagłówki, listy (myślnik i numer), pogrubienie, kod w grawisach,
linia pozioma, gołe adresy URL, akapity. Nic więcej nie jest potrzebne, bo
nic więcej apki nie produkują.
"""
from __future__ import annotations

import re

from markupsafe import Markup, escape

_POGRUBIENIE = re.compile(r"\*\*(.+?)\*\*")
_KOD = re.compile(r"`([^`]+)`")
# `[^\s<]` zatrzymuje adres na znaczniku - po ucieczce `<` bierze się wyłącznie
# z tagów, które dopisaliśmy sami krok wcześniej.
_ADRES = re.compile(r"(https?://[^\s<]+)")
_NAGLOWEK = re.compile(r"^(#{1,4})\s+(.*)$")
_PUNKT = re.compile(r"^[-*]\s+(.*)$")
_NUMER = re.compile(r"^\d+\.\s+(.*)$")


def _w_linii(tekst: str) -> str:
    """Znaczniki działające wewnątrz linii. Wołane WYŁĄCZNIE na tekście po ucieczce."""
    tekst = _POGRUBIENIE.sub(r"<strong>\1</strong>", tekst)
    tekst = _KOD.sub(r"<code>\1</code>", tekst)
    return _ADRES.sub(_link, tekst)


def _link(m: re.Match) -> str:
    """Adres na końcu zdania kończy się kropką albo przecinkiem - to już
    interpunkcja, nie część URL-a. Odcinamy ją z linku, ale ZOSTAWIAMY
    w tekście, bo inaczej zdanie traci kropkę."""
    adres, ogon = m.group(1), ""
    while adres and adres[-1] in ".,;:)":
        adres, ogon = adres[:-1], adres[-1] + ogon
    return (f'<a href="{adres}" target="_blank" rel="noopener noreferrer">{adres}</a>'
            + ogon)


def do_html(tekst: str) -> Markup:
    if not tekst:
        return Markup("")

    # TO JEST TA LINIA. Wszystko poniżej pracuje na tekście, w którym nie ma
    # już ani jednego znaku mogącego otworzyć element HTML.
    linie = str(escape(tekst)).split("\n")

    wynik: list[str] = []
    lista: str | None = None      # "ul" albo "ol", gdy jesteśmy w środku listy
    akapit: list[str] = []

    def zamknij_akapit() -> None:
        if akapit:
            wynik.append("<p>" + "<br>".join(akapit) + "</p>")
            akapit.clear()

    def zamknij_liste() -> None:
        nonlocal lista
        if lista:
            wynik.append(f"</{lista}>")
            lista = None

    for linia in linie:
        goła = linia.strip()

        if not goła:
            zamknij_akapit()
            zamknij_liste()
            continue

        if goła.startswith("---"):
            zamknij_akapit()
            zamknij_liste()
            wynik.append("<hr>")
            continue

        if m := _NAGLOWEK.match(goła):
            zamknij_akapit()
            zamknij_liste()
            # h1 zostawiamy tytułowi strony - nagłówek treści zaczyna się od h2,
            # żeby struktura dokumentu miała sens dla czytnika ekranu.
            poziom = min(2 + len(m.group(1)) - 1, 5)
            wynik.append(f"<h{poziom}>{_w_linii(m.group(2))}</h{poziom}>")
            continue

        for wzorzec, rodzaj in ((_PUNKT, "ul"), (_NUMER, "ol")):
            if m := wzorzec.match(goła):
                zamknij_akapit()
                if lista != rodzaj:
                    zamknij_liste()
                    wynik.append(f"<{rodzaj}>")
                    lista = rodzaj
                wynik.append(f"<li>{_w_linii(m.group(1))}</li>")
                break
        else:
            # Linia wcięta pod punktem listy to jego ciąg dalszy - tak wygląda
            # lista źródeł asystenta badawczego (adres i fragment pod tytułem).
            if lista and linia.startswith("  ") and wynik and wynik[-1].endswith("</li>"):
                wynik[-1] = wynik[-1][: -len("</li>")] + f"<br><span class='ciag'>{_w_linii(goła)}</span></li>"
            else:
                zamknij_liste()
                akapit.append(_w_linii(goła))

    zamknij_akapit()
    zamknij_liste()
    return Markup("".join(wynik))
