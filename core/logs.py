"""Podgląd logów dla administratora.

Po co: gdy zadanie kończy się błędem, użytkownik dostaje jedno zdanie po polsku
(`core/jobs.py::_friendly_error`) - i słusznie, bo traceback w interfejsie nikomu
nie pomaga. Ale ten traceback musi gdzieś być. Do tej pory był wyłącznie
w wyjściu procesu, czyli w `docker compose logs` - a to znaczy, że diagnoza
wymagała dostępu do serwera. Teraz te same rekordy lądują dodatkowo w buforze
w pamięci i widać je pod `/admin/logs`.

Bufor, nie plik: log ma pomóc zrozumieć, co się właśnie stało, a nie być
archiwum. Trwały zapis to zadanie dla `docker compose logs` albo dla systemd,
i one dalej dostają wszystko - ten handler niczego nie przechwytuje na wyłączność.
"""
from __future__ import annotations

import logging
import os
import re
import threading
from collections import deque
from datetime import datetime, timezone

# Ile rekordów trzymamy. Przy tysiącu wpisów strona i tak przestaje być
# czytelna, a pamięć rośnie liniowo z długością komunikatów.
POJEMNOSC = int(os.getenv("HUB_LOG_BUFFER", "500"))

# Sekrety, które mogą wejść do logu z cudzej biblioteki. Nasze providery
# trzymają klucz w nagłówku, więc httpx go nie wypisze - ale wystarczy jeden
# provider z kluczem w adresie (patrz notatka o Tavily MCP), żeby klucz wyciekł
# na stronę, którą ogląda człowiek. Taniej zamazać, niż potem tłumaczyć.
_SEKRETY = re.compile(
    r"(?i)\b(bearer\s+|api[_-]?key=|token=|tavilyApiKey=|key=)([A-Za-z0-9._\-]{8,})"
)


def zamaz(tekst: str) -> str:
    return _SEKRETY.sub(lambda m: f"{m.group(1)}***", tekst)


class BuforLogow(logging.Handler):
    """Handler trzymający ostatnie rekordy w pamięci procesu.

    `deque(maxlen=...)` sam wyrzuca najstarsze, więc nie ma czego sprzątać.
    Zapis jest pod zamkiem, bo loguje kilka wątków naraz: żądania HTTP,
    wątki zadań i watchdog.
    """

    def __init__(self, pojemnosc: int = POJEMNOSC):
        super().__init__()
        self._wpisy: deque[dict] = deque(maxlen=pojemnosc)
        self._zamek = threading.Lock()

    def emit(self, record: logging.LogRecord) -> None:
        try:
            wpis = {
                "czas": datetime.fromtimestamp(record.created, timezone.utc),
                "poziom": record.levelname,
                "logger": record.name,
                "watek": record.threadName or "",
                "tresc": zamaz(record.getMessage()),
                # Traceback jest tu najcenniejszy: to jedyna rzecz, której
                # użytkownik NIE zobaczy w komunikacie o błędzie zadania.
                "traceback": zamaz(self.format_exception(record)),
            }
        except Exception:
            # Logowanie nie ma prawa wywrócić aplikacji, którą loguje.
            return
        with self._zamek:
            self._wpisy.append(wpis)

    @staticmethod
    def format_exception(record: logging.LogRecord) -> str:
        if not record.exc_info:
            return ""
        import traceback

        return "".join(traceback.format_exception(*record.exc_info))

    def wpisy(self, poziom: str = "", szukaj: str = "", limit: int = 200) -> list[dict]:
        """Najnowsze na górze - przy diagnozie patrzy się na koniec, nie na początek."""
        with self._zamek:
            dane = list(self._wpisy)

        if poziom:
            progi = ["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
            try:
                od = progi.index(poziom.upper())
                dozwolone = set(progi[od:])
                dane = [w for w in dane if w["poziom"] in dozwolone]
            except ValueError:
                pass

        if szukaj:
            igla = szukaj.lower()
            dane = [
                w for w in dane
                if igla in w["tresc"].lower()
                or igla in w["logger"].lower()
                or igla in w["traceback"].lower()
            ]

        return list(reversed(dane))[:limit]

    def wyczysc(self) -> None:
        with self._zamek:
            self._wpisy.clear()


_bufor: BuforLogow | None = None


def bufor() -> BuforLogow:
    return _bufor or podepnij()


def podepnij(poziom: int = logging.INFO) -> BuforLogow:
    """Wpina bufor pod główny logger. Wołane raz, przy starcie aplikacji.

    Podpinamy się do ROOT loggera, więc łapiemy też cudze biblioteki - w tym
    `httpx`, który wypisuje każde wyjście na zewnątrz. To dzięki niemu widać
    w logu, do czego hub próbował się dobić i jak długo to trwało.
    """
    global _bufor
    if _bufor is None:
        _bufor = BuforLogow()
        _bufor.setLevel(poziom)
        logging.getLogger().addHandler(_bufor)
    return _bufor
