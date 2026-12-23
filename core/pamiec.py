"""Trwała pamięć w pliku, dzielona na przestrzenie nazw.

Po co przestrzeń nazw: pamięć bez niej to jeden globalny worek. Druga apka
albo drugi agent w tej samej apce nadpisywałby cudze wpisy, a przy pięciu
agentach nie dałoby się nawet powiedzieć, który co zapamiętał. Przestrzeń
jest w nazwie pliku, więc separacja jest fizyczna, nie umowna - żeby zajrzeć
do cudzej pamięci, trzeba jawnie podać cudzą nazwę.

Nazwij przestrzeń tak, jak nazywa się to, co ją posiada:

    Katalog("researcher.zrodla")          # apka
    Katalog("nvc.agent-empatii")          # jeden agent z pięciu
    Katalog("nvc.agent-podsumowan")

Czego to NIE jest: to nie jest pamięć rozmowy (ta siedzi w `app_sessions.state`
i ginie razem z sesją) ani pamięć z wyszukiwaniem po znaczeniu (`memories`
+ wektory, patrz roadmapa). To jest miejsce na kilkadziesiąt trwałych wpisów,
które da się nazwać po imieniu i poprawić edytorem.

Wpisy wbudowane pochodzą z KODU i nie są zapisywane do pliku. Dzięki temu
ich poprawka dojeżdża razem z wersją i nie da się jej zamrozić w cudzym pliku.
"""
from __future__ import annotations

import logging
import os
import re
import threading

import yaml

from core.config import DATA_DIR

log = logging.getLogger(__name__)

KATALOG_PAMIECI = DATA_DIR / "pamiec"

# Nazwa przestrzeni staje się nazwą pliku, więc nie może wyjść poza katalog.
PRZESTRZEN = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
# Klucz wpisu trafia do typu Literal wysyłanego modelowi i bywa w adresie URL.
KLUCZ = re.compile(r"^[a-z0-9][a-z0-9-]{1,31}$")
# Identyfikator użytkownika staje się nazwą pliku, więc tak samo jak przestrzeń
# nie może wyjść poza katalog. W hubie to heks z `uuid4`, ale regexp jest
# tu po to, żeby nie musieć w to wierzyć.
UZYTKOWNIK = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")

# Blokada na PLIK, nie jedna globalna: dwa agenty piszące do dwóch różnych
# pamięci nie mają powodu na siebie czekać - a po dołożeniu osi użytkownika
# nie mają go też dwie osoby piszące do tej samej przestrzeni.
_zamki: dict[str, threading.Lock] = {}
_zamek_zamkow = threading.Lock()


def _zamek(klucz: str) -> threading.Lock:
    with _zamek_zamkow:
        return _zamki.setdefault(klucz, threading.Lock())


class Katalog:
    """Słownik wpisów, który przeżywa restart. Jedna przestrzeń = jeden plik."""

    def __init__(self, przestrzen: str, wbudowane: dict[str, dict] | None = None,
                 uzytkownik: str | None = None):
        """`uzytkownik` rozdziela pamięć na osoby: plik ląduje wtedy
        w podkatalogu przestrzeni, jeden na osobę.

            Katalog("zrodla")                    -> pamiec/zrodla.yaml
            Katalog("komiks", uzytkownik="a1b2") -> pamiec/komiks/a1b2.yaml

        Osi użytkownika długo tu NIE BYŁO i to była słuszna decyzja: katalog
        źródeł jest wspólny dla instancji i rozbicie go na osoby nie miałoby
        sensu. Doszła przy pierwszym realnym użyciu - bohater i odcinki serii
        komiksowej są własnością konkretnej firmy, a nie instancji, więc dwie
        firmy na jednym hubie nie mogą sobie nawzajem podmieniać Ryśka.
        """
        if not PRZESTRZEN.match(przestrzen or ""):
            raise ValueError(
                f"Nieprawidłowa nazwa przestrzeni pamięci: {przestrzen!r}. "
                "Dozwolone są małe litery, cyfry, kropka, myślnik i podkreślenie."
            )
        if uzytkownik is not None and not UZYTKOWNIK.match(uzytkownik):
            raise ValueError(f"Nieprawidłowy identyfikator użytkownika: {uzytkownik!r}")

        self.przestrzen = przestrzen
        self.uzytkownik = uzytkownik
        self.wbudowane = wbudowane or {}
        self.plik = (
            KATALOG_PAMIECI / przestrzen / f"{uzytkownik}.yaml" if uzytkownik
            else KATALOG_PAMIECI / f"{przestrzen}.yaml"
        )

    # --- odczyt ------------------------------------------------------------

    def dopisane(self) -> dict[str, dict]:
        """Same wpisy z pliku, bez wbudowanych.

        Publiczne, bo warstw bywa więcej niż dwie: katalog źródeł składa się
        z kodu, `config.yaml` i tego pliku. Kto ma trzy warstwy, ten składa
        je u siebie - inaczej musiałby podać wszystkie przy tworzeniu obiektu
        i zamroziłby je na czas życia procesu.
        """
        return self._dopisane()

    def _dopisane(self) -> dict[str, dict]:
        if not self.plik.exists():
            return {}
        try:
            dane = yaml.safe_load(self.plik.read_text(encoding="utf-8")) or {}
            return dane.get("wpisy") or {}
        except Exception:
            # Uszkodzony plik nie może zabrać hubowi wpisów wbudowanych -
            # inaczej przestaje działać także to, co z pamięcią nie ma nic wspólnego.
            log.exception("Nie udało się wczytać %s - zostają same wpisy wbudowane",
                          self.plik)
            return {}

    def wszystkie(self) -> dict[str, dict]:
        """Wbudowane plus dopisane. Dopisany o tym samym kluczu wygrywa."""
        return {**self.wbudowane, **self._dopisane()}

    def get(self, klucz: str) -> dict | None:
        return self.wszystkie().get(klucz)

    # --- zapis -------------------------------------------------------------

    def zapisz(self, klucz: str, wpis: dict) -> dict:
        if not KLUCZ.match(klucz or ""):
            raise ValueError(
                f"Nieprawidłowy klucz wpisu: {klucz!r}. Dozwolone są małe litery, "
                "cyfry i myślnik, od 2 do 32 znaków."
            )
        with _zamek(str(self.plik)):
            dopisane = self._dopisane()
            dopisane[klucz] = wpis
            self._zapisz_plik(dopisane)
        return wpis

    def usun(self, klucz: str) -> bool:
        """Usuwa wpis DOPISANY. Wbudowanego nie da się skasować - wróciłby przy
        następnym starcie i wyglądałoby to na usterkę, a nie na decyzję."""
        with _zamek(str(self.plik)):
            dopisane = self._dopisane()
            if klucz not in dopisane:
                return False
            del dopisane[klucz]
            self._zapisz_plik(dopisane)
        return True

    def _zapisz_plik(self, dopisane: dict[str, dict]) -> None:
        """Zapis przez plik tymczasowy i podmianę: przerwany zapis zostawiłby
        pamięć uszkodzoną, a czyta ją każde żądanie."""
        self.plik.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.plik.with_suffix(".yaml.tmp")
        tmp.write_text(
            f"# Pamięć: {self.przestrzen}\n"
            "# Plik możesz edytować ręcznie - hub czyta go przy każdym użyciu.\n"
            "# Wpisy wbudowane siedzą w kodzie i tutaj ich nie ma.\n"
            + yaml.safe_dump({"wpisy": dopisane}, allow_unicode=True, sort_keys=True),
            encoding="utf-8",
        )
        os.replace(tmp, self.plik)
