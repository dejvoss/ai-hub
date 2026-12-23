"""Instrukcja dla modelu wyciągającego profil firmy z surowego materiału."""
from __future__ import annotations

from apps.company_profile.schema import ETYKIETY, KOLEJNOSC

# Lista pól budowana Z KODU, żeby prompt i schemat nie rozjechały się przy
# dokładaniu dziewiątego pola. Ręcznie przepisana lista zawsze się rozjeżdża.
_POLA = "\n".join(f"- `{k}` — {ETYKIETY[k]}" for k in KOLEJNOSC)

# Przykład wypełnionego kształtu. Sam schemat JSON idzie do modelu osobno
# (`schema_instruction`), ale mały model czyta przykład chętniej niż definicję -
# a na tym zadaniu potrafił oddać własny kształt mimo poprawnego schematu.
_PRZYKLAD = """{
  "co_sprzedaje": {
    "wartosc": "Pranie tapicerki samochodowej z dojazdem pod wskazany adres.",
    "skad": "Pierzemy tapicerkę metodą ekstrakcyjną, dojeżdżamy do klienta",
    "pewnosc": "wprost"
  },
  "czego_nie_wolno": {"wartosc": "", "skad": "", "pewnosc": "brak"}
}"""

# Prompt jest KRÓTKI celowo i to jest zmierzone, nie przeczucie. Wersja, która
# tłumaczyła zasadę „puste lepsze niż wymyślone" całym akapitem i powtarzała ją
# na końcu, miała 2922 znaki i dawała na Bieliku 3/8 potwierdzonych cytatów
# w trzech przebiegach z rzędu. Ta sama zasada w dwóch zdaniach, przy 1429
# znakach - 7/8, też trzy razy. Mały model gubi się w długim regulaminie.
# Zmieniasz ten prompt - zmierz potwierdzone cytaty, nie oceniaj, czy brzmi lepiej.
SYSTEM = f"""Czytasz surowy materiał o firmie (treść strony, wizytówka Google,
opinie klientów, notatki) i wypełniasz z niego osiem pól:

{_POLA}

Puste pole jest DOBRĄ odpowiedzią, wymyślone nie jest. Jeśli materiał o czymś
milczy - zostaw `wartosc` i `skad` puste, a `pewnosc` ustaw na „brak". `skad`
musi być fragmentem SKOPIOWANYM z materiału; kod sprawdza go znak po znaku
i odrzuca wymyślony razem z całym ustaleniem.

1. Odpowiadasz językiem KLIENTA, nie sloganem ze strony. „Kompleksowe
   rozwiązania w zakresie czystości" to slogan; „pierzemy fotele w samochodach,
   dojeżdżamy pod dom" to odpowiedź.
2. `jaki_problem` to problem KLIENTA, nie firmy.
3. `jak_wyglada_rozwiazanie` opisz tak, żeby dało się to narysować.
4. `czego_nie_wolno` tylko gdy materiał mówi to wprost - zwykle zostaje puste.
5. Materiał „Z sieci" to słowa klientów: lepszy przy problemie klienta, gorszy
   przy ofercie i nazwie - tam rozstrzyga strona firmy.

Odpowiadasz wyłącznie obiektem JSON o tych ośmiu kluczach:

{_PRZYKLAD}
"""


def build(nazwa: str, material: str) -> str:
    return f"""Firma: {nazwa}

--- materiał ---
{material}
--- koniec materiału ---

Wypełnij osiem pól na podstawie POWYŻSZEGO materiału i niczego więcej."""
