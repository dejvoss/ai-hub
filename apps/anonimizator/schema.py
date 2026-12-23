"""Kształt odpowiedzi anonimizatora. Opisy pól są instrukcją dla modelu.

Rodzaj jest Enumem, nie wolnym tekstem: dzięki temu model nie wymyśli własnej
kategorii (`"nickname"`, `"identyfikator"`), a kod ma pewność, który
placeholder nadać. Ta sama zasada co w asystencie badawczym z unią narzędzi -
logika, która musi być pewna, siedzi w typie, nie w prompcie.
"""
from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field


class Rodzaj(str, Enum):
    OSOBA = "osoba"
    TELEFON = "telefon"
    EMAIL = "email"
    ADRES = "adres"
    FIRMA = "firma"
    INNE = "inne"


# Etykieta placeholdera widoczna w wyniku. Trzymamy je na górze i ASCII, bo
# wchodzą do pliku tekstowego, który ktoś może potem przeszukiwać grep-em.
ETYKIETY: dict[Rodzaj, str] = {
    Rodzaj.OSOBA: "OSOBA",
    Rodzaj.TELEFON: "TELEFON",
    Rodzaj.EMAIL: "EMAIL",
    Rodzaj.ADRES: "ADRES",
    Rodzaj.FIRMA: "FIRMA",
    Rodzaj.INNE: "INNE",
}


class Encja(BaseModel):
    original: str = Field(
        ...,
        description=(
            "Dokładny ciąg znaków z tekstu — kopia 1:1. Nie tłumacz, nie "
            "poprawiaj literówek, nie zmieniaj wielkości liter ani interpunkcji."
        ),
    )
    rodzaj: Rodzaj = Field(
        ...,
        description=(
            "Rodzaj danej: osoba (imię/nazwisko), telefon, email, "
            "adres (ulica, kod, miasto razem), firma (konkretna nazwa), inne."
        ),
    )


class Plan(BaseModel):
    # Lista jest wymagana - pole opcjonalne pozwalało modelowi oddać JSON bez
    # tego klucza, a wtedy walidacja przechodzi i zadanie kończy się cicho
    # bez żadnej anonimizacji. Pusta lista jest OK (tekst bez danych osobowych),
    # brak klucza - nie.
    encje: list[Encja] = Field(
        ...,
        description=(
            "Wszystkie dane osobowe z tekstu, każda jako osobny wpis. "
            "Jeśli imię odmienia się (Janek / Janka / Jankowi), podaj KAŻDĄ "
            "formę osobno. Pusta lista znaczy: w tekście nic do zasłonięcia."
        ),
    )
