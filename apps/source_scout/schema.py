"""Kontrakty z modelem dla wyszukiwarki źródeł."""
from __future__ import annotations

from typing import Annotated, Literal, Union

from pydantic import BaseModel, Field, create_model


class Zapytanie(BaseModel):
    """Komplet zapytań dla JEDNEGO języka.

    Nie jedno hasło, tylko kilka. Sprawdzone na żywym API: zawężone do tej
    samej domeny „licytacja komputery laptopy monitory" zwraca ZERO wyników,
    a „sprzedaż majątku upadłego ruchomości" - cztery. To jest ta sama myśl,
    inaczej powiedziana. Jedno sformułowanie to loteria, i to przegrywana
    tym częściej, im bardziej wyspecjalizowana strona.

    Języka nie zgadujemy z kodu: to model wie, że aukcje syndyka opisuje się
    po polsku, a preprinty o pamięci agentów po angielsku.
    """

    jezyk: str = Field(..., description="Dwuliterowy kod języka: pl, en, de, fr.")
    szukanie: list[str] = Field(
        ...,
        min_length=2,
        max_length=5,
        description="Zapytania SZUKAJĄCE STRON, które publikują takie materiały. "
        "Każde z INNEJ kombinacji wymiarów tematu, nie przestawienie tych samych "
        "słów. Każde zawiera wyraz o charakterze miejsca: serwis, portal, "
        "giełda, katalog, archiwum, ogłoszenia.",
    )
    proba: list[str] = Field(
        ...,
        min_length=2,
        max_length=4,
        description="Zapytania sprawdzające TREŚĆ pojedynczej strony. Samo sedno "
        "tematu, BEZ wyrazów o miejscu - użyjemy ich wewnątrz konkretnej domeny, "
        "gdzie pytanie 'gdzie to jest' nie ma sensu. Też w różnych "
        "sformułowaniach terminologicznych, bo jedno bywa nietrafione.",
    )


class NowyZestaw(BaseModel):
    """Wariant: temat nie pasuje do niczego, co już mamy."""

    rodzaj: Literal["nowy"] = "nowy"
    nazwa: str = Field(
        ...,
        description="Krótka nazwa techniczna: małe litery, cyfry i myślnik, "
        "2-32 znaki, bez polskich znaków. Np. 'likwidacje-firm'.",
    )
    etykieta: str = Field(
        ..., description="Nazwa dla człowieka, widoczna w formularzu. Do 40 znaków."
    )
    opis: str = Field(
        ...,
        description="Jedno zdanie: czego szuka się w tych źródłach. Trafi do "
        "instrukcji agenta, więc ma mu powiedzieć, KIEDY po nie sięgnąć.",
    )


def zbuduj_propozycje(istniejace: dict[str, dict]) -> type[BaseModel]:
    """Buduje PropozycjaPresetu z listą istniejących zestawów W ŚRODKU TYPU.

    Bez tego etykieta była zwykłym polem tekstowym i model wymyślał ją przy
    każdym uruchomieniu od nowa: „likwidacje-firm", „likwidacje-sprzetu-
    komputerowego", „sprzet-komputerowy-licytacje" - trzy zestawy na jedną
    rzecz, a katalog rozsypany na kawałki, z których każdy zna po trzy domeny.

    Zwrotnica zamiast prośby: model wybiera JEDEN z dwóch wariantów, a przy
    „dopisz do istniejącego" nazwa jest typu Literal z katalogu. Nie może więc
    wskazać zestawu, którego nie ma, ani przekręcić nazwy istniejącego -
    walidacja odrzuci jedno i drugie, zamiast po cichu założyć czwarty zestaw.
    """
    if istniejace:
        nazwy = tuple(sorted(istniejace))
        opisy = "; ".join(
            f"'{n}' - {istniejace[n].get('opis') or istniejace[n].get('etykieta', n)}"
            for n in nazwy
        )
        Istniejacy = create_model(
            "IstniejacyZestaw",
            __doc__="Wariant: temat mieści się w zestawie, który już mamy.",
            rodzaj=(Literal["istniejacy"], "istniejacy"),
            nazwa=(Literal[nazwy], Field(..., description=f"Który zestaw: {opisy}")),
        )
        zestaw = Annotated[Union[Istniejacy, NowyZestaw], Field(discriminator="rodzaj")]
        opis_pola = (
            "Wybierz 'istniejacy' i podaj nazwę, jeśli temat mieści się w którymś "
            "z zestawów wyżej - lepiej poszerzyć jeden niż mnożyć podobne. "
            "'nowy' tylko wtedy, gdy naprawdę żaden nie pasuje."
        )
    else:
        zestaw, opis_pola = NowyZestaw, "Katalog jest pusty - utwórz nowy zestaw."

    return create_model(
        "PropozycjaPresetu",
        zestaw=(zestaw, Field(..., description=opis_pola)),
        zapytania=(
            list[Zapytanie],
            Field(..., min_length=1, max_length=4,
                  description="Po jednym komplecie na każdy wskazany język - "
                              "dokładnie w tych językach i w tej kolejności."),
        ),
    )


class WerdyktZrodla(BaseModel):
    """Ocena jednego kandydata, wydawana już PO próbnym wyszukiwaniu.

    Model nie ocenia domeny z pamięci - dostaje listę tego, co ta domena
    faktycznie zwróciła na zapytanie z tematu, i orzeka o dowodach.
    """

    przydatne: bool = Field(
        ...,
        description="Czy ta domena systematycznie publikuje materiały, których "
        "szuka użytkownik. NIE 'czy to znana strona' - tylko czy znalezione "
        "wyniki są tym, o co chodzi.",
    )
    pewnosc: Literal["high", "medium", "low"] = Field(
        ...,
        description="'high' - wyniki jednoznacznie na temat; 'medium' - część "
        "trafia; 'low' - wyniki przypadkowe albo domena jest tylko pośrednikiem.",
    )
    dowod: str = Field(
        default="",
        description="TYTUŁ jednego znaleziska, które potwierdza, że strona ma "
        "dokładnie ten przedmiot. Pusty, gdy żadne go nie potwierdza - wtedy "
        "`przydatne` musi być false.",
    )
    powod: str = Field(
        ..., description="Jedno zdanie uzasadnienia, oparte na znalezionych wynikach."
    )
