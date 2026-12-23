"""Kształt decyzji agenta i kształt odpowiedzi. To są kontrakty z modelem.

Opisy pól (`description`) trafiają do JSON Schema wysyłanego providerowi, więc
są instrukcją dla modelu, nie komentarzem dla człowieka.

Sedno całej apki siedzi w `ResearchPlan.tool`: unia trzech narzędzi. Model nie
dostaje listy narzędzi w prompcie i nie zgaduje - wypełnia formularz, w którym
fizycznie nie da się wybrać niczego spoza listy.
"""
from __future__ import annotations

from typing import Annotated, Literal, Union

from pydantic import BaseModel, Field, create_model

# Ile najwyżej źródeł zwracamy. Powyżej tego synteza robi się powierzchowna,
# a koszt rośnie liniowo.
MAX_ZRODEL = 5


class WebSearchTool(BaseModel):
    """Ogólne wyszukiwanie w internecie. Siatka bezpieczeństwa: trafia tu
    wszystko, co nie pasuje do newsów ani do zaufanej domeny."""

    tool_name: Literal["web_search"] = "web_search"
    query: str = Field(
        ...,
        description="Znormalizowane, precyzyjne zapytanie do wyszukiwarki, "
        "bez zwrotów grzecznościowych i bez słów typu 'znajdź mi'.",
    )
    max_results: int = Field(default=MAX_ZRODEL, ge=1, le=MAX_ZRODEL)


class NewsSearchTool(BaseModel):
    """Bieżące wydarzenia i ogłoszenia. Liczy się świeżość, nie popularność."""

    tool_name: Literal["news_search"] = "news_search"
    query: str = Field(..., description="Temat newsa albo wydarzenia.")
    # Dwie wartości zamiast pola na datę: model, który dostaje pole tekstowe,
    # zaczyna wymyślać formaty dat, których wyszukiwarka nie przyjmie.
    time_range: Literal["day", "week"] = Field(
        default="day",
        description="'day' dla najświeższych newsów, 'week' dla przeglądu tygodnia.",
    )
    max_results: int = Field(default=MAX_ZRODEL, ge=1, le=MAX_ZRODEL)


def zbuduj_domain_search(presety: dict[str, dict]) -> type[BaseModel]:
    """Buduje DomainSearchTool z listą presetów Z KATALOGU, nie z kodu.

    To jest jedyny powód, dla którego ta klasa powstaje w czasie działania.
    `Literal` musi wymieniać presety, które istnieją TERAZ - a katalog zmienia
    się, gdy wyszukiwarka źródeł coś dopisze. Gdyby lista była wpisana w kod,
    model fizycznie nie mógłby wybrać źródła dodanego po starcie huba:
    walidacja odrzuciłaby własną nazwę presetu jako niedozwoloną wartość.

    Zawężanie w drugą stronę też działa: preset usunięty z katalogu znika
    z typu, więc model nie ma jak wskazać czegoś, czego już nie ma.
    """
    nazwy = tuple(sorted(presety)) or ("web",)
    opis = "; ".join(
        f"'{n}' - {presety.get(n, {}).get('opis', n)}" for n in nazwy
    )
    return create_model(
        "DomainSearchTool",
        __doc__="Wyszukiwanie w konkretnej, zaufanej domenie. Zamiast szukać "
                "poziomo (cały internet), szukamy pionowo - w jednym silosie "
                "o znanej jakości.",
        tool_name=(Literal["domain_search"], "domain_search"),
        query=(str, Field(..., description="Zagadnienie do wyszukania.")),
        domain_preset=(Literal[nazwy], Field(..., description=opis)),
        max_results=(int, Field(default=MAX_ZRODEL, ge=1, le=MAX_ZRODEL)),
    )


def zbuduj_plan(domenowe: type[BaseModel]) -> type[BaseModel]:
    """Cały ResearchPlan na ten jeden przebieg.

    Klasę narzędzia domenowego BIERZEMY, a nie budujemy tutaj: dwa wywołania
    `create_model` dają dwie różne klasy o tej samej nazwie, a instancja
    jednej nie przechodzi walidacji drugiej. Kto buduje plan, buduje najpierw
    narzędzie i przekazuje je dalej - wtedy w jednym przebiegu jest jedna klasa.

    Znacznik `tool_name` w każdym narzędziu jest typu Literal, więc służy za
    dyskryminator unii. Bez niego walidator dopasowuje odpowiedź do wariantów
    po kolei i przy pomyłce modelu bierze pierwszy, który się "prawie" zgadza.
    Z dyskryminatorem schemat niesie jawną mapę nazwa -> wariant.
    """
    narzedzie = Annotated[
        Union[WebSearchTool, NewsSearchTool, domenowe],
        Field(discriminator="tool_name"),
    ]
    return create_model(
        "ResearchPlan",
        thought_process=(
            str,
            Field(..., description="Krótkie uzasadnienie wyboru narzędzia. "
                                   "Najpierw uzasadnij, potem wypełnij pole `tool`."),
        ),
        tool=(narzedzie, Field(..., description="Dokładnie jedno narzędzie, "
                                                "najlepiej pasujące do intencji.")),
    )


class WariantJezykowy(BaseModel):
    jezyk: str = Field(..., description="Dwuliterowy kod języka: en, de, fr.")
    tekst: str = Field(..., description="To samo pytanie, ale terminami, których "
                                        "faktycznie używa się w tym języku.")


class WarianyZapytania(BaseModel):
    """Dodatkowe języki dla jednego zapytania.

    Nie tłumaczenie słowo w słowo: chodzi o hasło, które w danym języku
    faktycznie coś znajdzie. „Aukcje syndyka" to po niemiecku
    „Insolvenzverwertung", a nie kalka polskiej frazy.
    """

    warianty: list[WariantJezykowy] = Field(
        ..., min_length=1, max_length=3,
        description="Po jednym wariancie na każdy wskazany język, poza tym, "
                    "w którym zapytanie już jest.",
    )


class NormalizedQuery(BaseModel):
    """Gdy użytkownik sam wskazał, gdzie szukać, modelowi zostaje jedno
    zadanie: zamienić zdanie na hasło do wyszukiwarki."""

    query: str = Field(
        ...,
        description="Znormalizowane hasło do wyszukiwarki: same słowa kluczowe, "
        "bez zwrotów grzecznościowych, bez trybu rozkazującego.",
    )


class CitedSource(BaseModel):
    """Odwołanie do źródła po numerze, a NIE po tytule i adresie.

    Gdyby model przepisywał URL-e, przepisywałby je z błędami - a zmyślony
    link wygląda dokładnie jak prawdziwy. Numer da się sprawdzić: albo
    wskazuje na wynik, który faktycznie mamy, albo go odrzucamy.
    """

    id: int = Field(..., ge=1, description="Numer źródła z sekcji <sources>.")
    relevance: str = Field(
        ..., description="Jedno zdanie: dlaczego to źródło jest istotne dla odpowiedzi."
    )


class ResearchAnswer(BaseModel):
    """Wynik fazy Synthesis."""

    summary: str = Field(
        ...,
        description="Bezpośrednia odpowiedź na pytanie, 2-4 zdania, "
        "z odnośnikami do źródeł w formacie [1], [2].",
    )
    key_findings: list[str] = Field(
        ...,
        min_length=1,
        max_length=6,
        description="Konkretne fakty w punktach, każdy z odnośnikiem do źródła.",
    )
    cited: list[CitedSource] = Field(
        ...,
        min_length=1,
        description="Numery źródeł faktycznie zacytowanych w tekście.",
    )
    confidence: Literal["high", "medium", "low"] = Field(
        ...,
        description="'high' - kilka zgodnych źródeł; 'medium' - jedno lub dwa, "
        "albo częściowe pokrycie tematu; 'low' - źródła pośrednie, stare lub sprzeczne.",
    )
    limitations: str | None = Field(
        default=None,
        description="Czego NIE udało się ustalić albo co wymaga dalszego sprawdzenia.",
    )
