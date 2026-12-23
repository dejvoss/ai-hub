"""Kształty odpowiedzi scenarzysty. Opisy pól to instrukcja dla modelu."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

# Te same osiem pól, co w profilu firmy - scenarzysta zaczyna od gotowego
# profilu i dopytuje WYŁĄCZNIE o to, czego w nim brakuje.
POLE = Literal[
    "co_sprzedaje", "kto_klient", "jaki_problem", "kiedy_sie_pojawia",
    "co_dostaje_klient", "jak_wyglada_rozwiazanie", "czego_nie_wolno", "marka",
]


class Ocena(BaseModel):
    """Werdykt o JEDNYM polu. Model ocenia to, co usłyszał - nie planuje rozmowy.

    Lista tych obiektów, a nie słownik: jedna wypowiedź wypełnia zwykle kilka
    pól naraz („pierzemy tapicerkę taksówkarzom, bo im pasażerowie rozlewają
    kawę" to trzy), przy czym jedne konkretnie, a inne nie. Płaski model
    z jednym `wystarczajace` nie ma jak tego powiedzieć.
    """

    pole: POLE
    wartosc: str = Field(..., description="Słowami użytkownika, nie parafraza")
    wystarczajace: bool = Field(..., description="Konkret czy slogan ze strony")
    czego_brakuje: str = Field("", description="Gdy nie wystarcza: czego brak. POWÓD, nie pytanie")


class TuraWywiadu(BaseModel):
    oceny: list[Ocena] = Field(..., description="Pola, które wypełnia ta wypowiedź")
    pytanie: str = Field(
        ..., description="Pytanie o pole WSKAZANE w instrukcji. Jedno zdanie, po polsku"
    )


class Bohater(BaseModel):
    imie: str = Field(..., description="Imię i nazwa zawodu, np. 'Rysiek, taksówkarz'")
    opis: str = Field(..., description="Dwa zdania: kim jest, co go wyróżnia")
    dlaczego: str = Field(
        ...,
        description="Dlaczego JEGO problem jest tym, który firma rozwiązuje. Jedno zdanie",
    )


class Propozycje(BaseModel):
    """Trzech kandydatów, nie jeden - wybieranie jest łatwiejsze niż ocenianie,
    a trzy propozycje od razu pokazują, czy agent zrozumiał branżę."""

    bohaterowie: list[Bohater] = Field(..., description="Dokładnie trzy propozycje")


class Seria(BaseModel):
    formula: str = Field(
        ...,
        description=(
            "Powtarzalny silnik serii w jednym zdaniu, np. 'każdy odcinek ktoś "
            "brudzi fotel w nowy sposób, a Rysiek radzi sobie inaczej niż ostatnio'"
        ),
    )
    tytuly: list[str] = Field(..., description="Od 4 do 8 tytułów odcinków na miesiąc")


class Kwestia(BaseModel):
    postac: str
    tekst: str = Field(..., description="Maksymalnie 90 znaków - dłuższy nie zmieści się w dymku")


class Scena(BaseModel):
    opis: str = Field(..., description="Co widać, po polsku. Jedno zdanie")
    dialog: list[Kwestia] = Field(
        default_factory=list, description="Najwyżej dwie kwestie; scena bez dymka to normalna rzecz"
    )


class Odcinek(BaseModel):
    tytul: str
    sceny: list[Scena] = Field(..., description="Od 4 do 6 scen - tyle mieści reel")

    def jako_linie(self) -> str:
        """Format czytany przez człowieka i przez reżysera: jedna scena na linię.

        Ten sam kształt, co sceny kolorowanki - linia bez kreski to sama scena
        bez dialogu, a parser po drugiej stronie nie ma prawa się o to wywrócić.
        """
        out = []
        for i, s in enumerate(self.sceny, start=1):
            dialog = "; ".join(f"{k.postac}: {k.tekst}" for k in s.dialog)
            out.append(f"{i}. {s.opis}" + (f" | {dialog}" if dialog else " |"))
        return "\n".join(out)


# --- poprawki: model wskazuje, CO zmienić, a nie pisze całości od nowa -------
#
# Pierwsza wersja przekazywała modelowi samą uwagę („poprzednia propozycja nie
# pasowała: …") bez poprzedniej wersji - więc nie miał z czego zachować reszty
# i pisał wszystko na nowo. Użytkownik prosił o zmianę punktu 1, a dostawał
# cztery nowe punkty i przepisany odcinek.
#
# Teraz model zwraca ŁATKĘ: numery i nową treść tylko tych pozycji, o które
# poproszono. Resztę kod przepisuje bez zmiany - i to jest gwarancja, a nie
# prośba w prompcie.


class ZmianaTytulu(BaseModel):
    numer: int = Field(..., description="Numer odcinka do zmiany, licząc od 1")
    tytul: str = Field(..., description="Nowy tytuł tego odcinka")


class PoprawkaSerii(BaseModel):
    formula: str = Field(
        "", description="Nowa formuła serii. PUSTE, jeśli formuła ma zostać bez zmian"
    )
    zmiany: list[ZmianaTytulu] = Field(
        default_factory=list,
        description="Tylko te odcinki, o które poproszono. Pozostałe pomijasz",
    )


class ZmianaSceny(BaseModel):
    numer: int = Field(..., description="Numer scены do zmiany, licząc od 1")
    opis: str = Field("", description="Nowy opis sceny. PUSTE = zostaw bez zmian")
    dialog: str = Field(
        "",
        description=(
            "Nowy dialog w formacie 'POSTAĆ: kwestia; POSTAĆ: kwestia'. "
            "PUSTE = zostaw bez zmian. Słowo 'brak' = usuń dialog z tej sceny"
        ),
    )


class PoprawkaOdcinka(BaseModel):
    tytul: str = Field("", description="Nowy tytuł odcinka. PUSTE = bez zmian")
    zmiany: list[ZmianaSceny] = Field(
        default_factory=list,
        description="Tylko te sceny, o które poproszono. Pozostałe pomijasz",
    )
