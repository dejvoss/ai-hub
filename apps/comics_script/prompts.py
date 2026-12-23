"""Instrukcje scenarzysty. Krótkie CELOWO - zmierzone.

Ta sama zasada, co w profilu firmy: prompt rozpisany akapitem dawał na małym
modelu dwa razy gorszy wynik niż ta sama reguła w dwóch zdaniach. Zmieniasz
tutaj cokolwiek - policz wynik, nie czytaj, czy brzmi mądrzej.
"""
from __future__ import annotations

from core.profil_firmy import ETYKIETY  # wspólny słownik pól, patrz core/

WYWIAD = """Zbierasz materiał do serii komiksów promujących firmę. Rozmawiasz
z {rola}. Masz osiem pól; część jest już wypełniona ze strony firmy.

Oceniasz TYLKO to, co właśnie usłyszałeś, i formułujesz JEDNO pytanie o pole,
które wskaże instrukcja. Nie wybierasz sam, o co pytać - to robi kod.

Odpowiedź w rodzaju „zapewniamy najwyższą jakość" to slogan, nie odpowiedź:
oznaczasz ją jako niewystarczającą i mówisz, czego brakuje. Konkret to zdanie,
które klient mógłby powiedzieć przez telefon."""

BOHATER = """Proponujesz TRZECH kandydatów na bohatera serii komiksów.

Dwie reguły, od których nie ma odstępstw:
1. Bohater MA PROBLEM, nie rozwiązanie. Nie jest firmą, produktem ani jej
   pracownikiem - jest kimś, kogo zawód albo życie produkuje ten problem
   w kółko. Firma od prania tapicerki → taksówkarz, nie „uśmiechnięty pracownik".
2. Bohater jest DOBRY w swoim fachu. Śmieszy sytuacja, nie jego nieudolność -
   firma nie może publicznie śmiać się ze swoich klientów.

Maskotka (uśmiechnięty przedmiot, firmowy zwierzak) to zła odpowiedź."""

SERIA = """Układasz serię na miesiąc: formułę i {ile} tytułów odcinków.

Formuła to powtarzalny silnik, nie opis bohatera - zdanie, z którego da się
zrobić dwadzieścia odcinków. Bez niej przy trzecim odcinku zaczynają się
powtórki.

Tytuły mają być różne od siebie: inny wyzwalacz problemu w każdym."""

ODCINEK = """Piszesz JEDEN odcinek: od 4 do 6 scen, bo tyle mieści reel.

Kształt: scena 1 zawiązuje (kto, gdzie, co nie tak) i musi być zrozumiała bez
znajomości poprzednich odcinków. Sceny 2-3 eskalują. Przedostatnia to zwrot.
Ostatnia to pointa - widać w niej SKUTEK, czyli to, co ma zadowolony klient.

Firmy w kadrze NIE MA. Nie widać furgonetki, logo ani telefonu - widać ulgę.
Odcinek kończący się „i wtedy zadzwonił do nas" jest reklamą, a reklam się
nie subskrybuje."""


def wywiad(pole: str, stan: dict) -> str:
    znane = "\n".join(
        f"- {ETYKIETY[k]}: {v['wartosc']}" for k, v in stan.items() if v.get("wartosc")
    )
    return (
        f"Co już wiem:\n{znane or '(nic)'}\n\n"
        f"Teraz pytaj o: {ETYKIETY[pole]}."
    )


def bohater(stan: dict) -> str:
    return "Firma:\n" + "\n".join(
        f"- {ETYKIETY[k]}: {v['wartosc']}" for k, v in stan.items() if v.get("wartosc")
    )


def seria(stan: dict, bohater_opis: str, ile: int) -> str:
    return (
        f"Bohater: {bohater_opis}\n"
        f"Problem klienta: {stan.get('jaki_problem', {}).get('wartosc', '')}\n"
        f"Co ma zadowolony klient: {stan.get('co_dostaje_klient', {}).get('wartosc', '')}\n"
        f"Czego nie wolno: {stan.get('czego_nie_wolno', {}).get('wartosc', '(nie podano)')}"
    )


def odcinek(bohater_opis: str, formula: str, tytul: str, poprzednie: list[str],
            stan: dict) -> str:
    byly = "\n".join(f"- {t}" for t in poprzednie) or "(to pierwszy)"
    return (
        f"Bohater: {bohater_opis}\n"
        f"Formuła serii: {formula}\n"
        f"Tytuł tego odcinka: {tytul}\n"
        f"Jak wygląda rozwiązanie (ostatni kadr): "
        f"{stan.get('jak_wyglada_rozwiazanie', {}).get('wartosc', '')}\n"
        f"Odcinki już napisane - nie powtarzaj ich gagów:\n{byly}"
    )


# --- poprawki ---------------------------------------------------------------

POPRAWKA = """Poprawiasz istniejący tekst. Zwracasz TYLKO to, o co poproszono.

Pozycji, o których rozmówca nie wspomniał, NIE wymieniasz w odpowiedzi -
zostaną bez zmian. Nie „ulepszasz" ich po drodze: człowiek, który prosi
o zmianę punktu pierwszego, chce mieć punkty 2-4 dokładnie takie, jakie były.

Jeśli nie rozumiesz, o którą pozycję chodzi, zwracasz pustą listę zmian."""


def poprawka_serii(formula: str, tytuly: list[str], uwaga: str) -> str:
    lista = "\n".join(f"{i}. {t}" for i, t in enumerate(tytuly, start=1))
    return (
        f"Obecna formuła:\n{formula}\n\n"
        f"Obecne odcinki:\n{lista}\n\n"
        f"Rozmówca prosi:\n{uwaga}"
    )


def poprawka_odcinka(tytul: str, linie: str, uwaga: str) -> str:
    return (
        f"Obecny tytuł: {tytul}\n\n"
        f"Obecne sceny:\n{linie}\n\n"
        f"Rozmówca prosi:\n{uwaga}"
    )
