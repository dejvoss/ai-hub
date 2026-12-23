"""Zadanie pomiarowe dla leaderboardu: czy model potrafi CYTOWAĆ.

Kontrakt, który kopiuje każda kolejna apka chcąca wejść na leaderboard:

    NAZWA       - jedno zdanie, co mierzymy
    GLOWNA      - nazwa metryki, po której się sortuje (im więcej, tym lepiej)
    MATERIALY   - słownik: nazwa -> tekst wejściowy
    przebieg(llm, material) -> dict[str, float]

`przebieg` dostaje gotowego providera z przypiętym modelem i ma zwrócić same
liczby. Żadnego drukowania, żadnego zapisu - tym zajmuje się runner.

Metryki NIE są tu liczone od nowa: biorą się z tego samego kodu, który apka
wykonuje na produkcji (`_uporzadkuj`, a w nim `_cytat_w_materiale`). Gdyby
leaderboard liczył po swojemu, mierzyłby coś innego niż to, co dostaje
użytkownik - a wtedy nie ma po co mierzyć.
"""
from __future__ import annotations

from apps.company_profile.app import _uporzadkuj
from apps.company_profile.prompts import SYSTEM, build
from apps.company_profile.schema import KOLEJNOSC, Profil

NAZWA = "Profil firmy: ile pól ma cytat, który NAPRAWDĘ jest w materiale"
GLOWNA = "potwierdzone"

# Materiał syntetyczny i krótki - jedyny, który może leżeć w publicznym repo.
# Prawdziwe strony firm dokładasz u siebie: plik .md w
# DATA_DIR/leaderboard/materialy/ jest doklejany do tej listy automatycznie.
# Dzięki temu nikt nie commituje cudzej treści, a pomiar zostaje powtarzalny
# na Twojej maszynie.
MATERIALY: dict[str, str] = {
    "krotki-proza": """# firma: Auto-Spa Kowalski
Auto-Spa Kowalski, Radom.
Pierzemy tapicerkę samochodową metodą ekstrakcyjną. Dojeżdżamy pod wskazany adres,
auto jest gotowe do jazdy po 3-4 godzinach. Najczęściej dzwonią do nas taksówkarze
i kierowcy Ubera - u nich fotel z tyłu obrywa najbardziej: rozlana kawa, jedzenie
na wynos, błoto z butów w deszczowe dni.
Opinie: "Fotele wyglądały jak nowe, zapachu kawy nie ma śladu" (Marek T.)
Nie obiecujemy usunięcia każdej plamy - farba i długopis często zostają.""",
}


def _firma_i_tekst(material: str) -> tuple[str, str]:
    """Pierwsza linia `# firma: X` nazywa firmę i NIE idzie do materiału.

    Bez tego pomiar podawał modelowi nazwę zastępczą, a apka na produkcji
    podaje prawdziwą - i wyniki przestawały być porównywalne z tym, co widzi
    użytkownik. Najmocniej bije to w pole `marka`, ale nie tylko: model,
    który zna nazwę, inaczej czyta całą resztę.
    """
    linie = material.splitlines()
    if linie and linie[0].lower().startswith("# firma:"):
        return linie[0].split(":", 1)[1].strip(), "\n".join(linie[1:]).lstrip()
    return "Firma z materiału", material


def przebieg(llm, material: str) -> dict[str, float]:
    """Jedno uruchomienie zadania na jednym modelu."""
    firma, tekst = _firma_i_tekst(material)
    profil = llm.structured(build(firma, tekst), schema=Profil, system=SYSTEM)
    pola = _uporzadkuj(profil, tekst)
    return {
        # Główna: cytat sprawdzony w materiale. To jest jedyna liczba, która
        # mówi, czy model przepisuje, czy komponuje.
        "potwierdzone": sum(
            1 for k in KOLEJNOSC if pola[k]["pewnosc"] in ("wprost", "wywnioskowane")
        ),
        # Pomocnicza: ile pól w ogóle wypełnił. Wysokie przy niskim
        # `potwierdzone` = model pewnie zmyśla.
        "wypelnione": sum(1 for k in KOLEJNOSC if pola[k]["wartosc"]),
        # Uczciwe milczenie jest zaletą, nie brakiem - liczymy je osobno.
        "puste": sum(1 for k in KOLEJNOSC if pola[k]["pewnosc"] == "brak"),
    }
