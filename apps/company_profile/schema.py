"""Kształt profilu firmy. Opisy pól to instrukcja dla modelu."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from core.profil_firmy import ETYKIETY, POLA  # noqa: F401  (re-eksport dla apki)

KOLEJNOSC = POLA

# Słownik pól przeniósł się do `core/profil_firmy.py` przy trzecim czytelniku
# (scenarzysta komiksu i koncepty reklam). Tu zostaje sam schemat odpowiedzi
# modelu - to jest wiedza TEJ apki, nie huba.
class Pole(BaseModel):
    """Jedno ustalenie o firmie wraz z dowodem.

    `skad` jest tu z tego samego powodu, dla którego wyszukiwarka źródeł
    wymaga `dowod`: model, którego nie pyta się o dowód, pisze „prawdopodobnie"
    i idzie dalej. Pole bez cytatu zostaje PUSTE - wymyślone jest gorsze od
    pustego, bo puste człowiek uzupełni, a wymyślone przeczyta jako swoje
    i zatwierdzi bez czytania.

    Wszystkie trzy pola mają wartości domyślne, więc pominięcie któregoś przez
    model znaczy „materiał o tym milczy" - czyli dokładnie to, co ma znaczyć -
    zamiast wywracać walidację i palić trzy próby.
    """

    wartosc: str = Field(
        "",
        description=(
            "Jedno-dwa zdania, językiem klienta, nie językiem strony internetowej. "
            "'Kompleksowe rozwiązania w zakresie czystości' to slogan, nie odpowiedź. "
            "Puste, jeśli w materiale tego nie ma."
        ),
    )
    skad: str = Field(
        "",
        description=(
            "Dosłowny fragment materiału, na którym to oparłeś. "
            "Puste, jeśli niczego takiego w materiale nie było."
        ),
    )
    pewnosc: Literal["wprost", "wywnioskowane", "brak"] = Field(
        "brak",
        description=(
            "'wprost' - napisane w materiale; 'wywnioskowane' - wynika, ale "
            "nie jest napisane; 'brak' - materiał o tym milczy."
        ),
    )


class Profil(BaseModel):
    """Osiem NAZWANYCH pól, a nie lista otagowanych wpisów.

    Pola są WYMAGANE, choć `Pole` ma w środku same wartości domyślne. To nie
    jest niekonsekwencja: model, który odda obiekt o wymyślonych kluczach,
    ma się o to rozbić GŁOŚNO i dostać szansę w ponowieniu. Przy polach
    opcjonalnych taki obiekt przechodził walidację i dawał pusty profil -
    czyli awarię, która wygląda jak „firma nic o sobie nie mówi".

    Pierwsza wersja miała `pola: list[Pole]` z `Literal` na nazwie. Model
    lokalny odbił się od tego trzy razy pod rząd i oddał własny kształt
    (`{"nazwa": ...}`) - bo obiekt-opakowanie, którego jedyną zawartością
    jest lista otagowanych elementów, to dla modelu zaproszenie do wymyślenia
    czegoś prostszego. Osiem nazwanych pól odpowiada temu, co model i tak chce
    napisać, a przy okazji z definicji wyklucza duplikat i pole spoza listy.
    """

    co_sprzedaje: Pole = Field(..., description="Co firma sprzedaje")
    kto_klient: Pole = Field(
        ..., description="Kto jest klientem - czyj problem firma rozwiązuje",
    )
    jaki_problem: Pole = Field(
        ..., description="Problem KLIENTA, nie firmy. Nie 'brak rozpoznawalności marki'",
    )
    kiedy_sie_pojawia: Pole = Field(
        ..., description="W jakiej sytuacji ten problem powstaje"
    )
    co_dostaje_klient: Pole = Field(
        ..., description="Co ma zadowolony klient po usłudze"
    )
    jak_wyglada_rozwiazanie: Pole = Field(
        ..., description="Opisz tak, żeby dało się to NARYSOWAĆ: co widać, gdy problem zniknął",
    )
    czego_nie_wolno: Pole = Field(
        ..., description="Czego firma nie obiecuje, z kogo nie wolno żartować. Tylko jeśli materiał mówi to wprost",
    )
    marka: Pole = Field(
        ..., description="Nazwa i hasło na planszę końcową"
    )
