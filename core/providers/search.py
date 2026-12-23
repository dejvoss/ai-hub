"""Wyszukiwanie w sieci. Czwarty rodzaj providera, obok LLM, ASR i obrazów.

Dwie różne operacje, nie jedna:

* `search(zapytanie)` - "znajdź strony o X". Oddaje FRAGMENTY stron, które
  wyszukiwarka sama wybrała: sto kilkadziesiąt znaków na trafienie. Wystarcza
  do syntezy z cytowaniem i po to istnieje.
* `pobierz(adres)` - "daj mi TĘ stronę, całą, jako markdown". Zmierzone na
  tym samym adresie: fragment z wyszukiwania 146 znaków, pobranie 1749 -
  a wskazanego adresu wyszukiwanie nie zwróciło w ogóle, bo nie ma jak mu
  go narzucić.

Apka nie wie, czy poszło żądanie do Tavily, czy odpowiedziała atrapa -
dokładnie tak samo, jak nie wie, czy liczy Ollama, czy OpenAI.

Dlaczego to jest w `core`, a nie w apce: profil `demo` i testy muszą działać
bez klucza i bez sieci. Gdyby klient siedział w apce, apka musiałaby mieć
`if profile == "demo"` - czyli tę jedną gałąź, której cała warstwa providerów
ma nie dopuścić.

Dlaczego httpx, a nie `tavily-python`: jeden endpoint POST i jeden kształt
odpowiedzi. Paczka dokładałaby zależność i własne wyjątki, nie dokładając
niczego, czego nie ma w tych trzydziestu liniach.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Protocol

import httpx

from core.providers.base import limit_czasu


@dataclass
class SearchHit:
    """Jedno trafienie. Wspólny kształt - apka nie ogląda surowego JSON-a.

    `content` to wyczyszczony fragment strony, a nie sam opis z wyników.
    To on idzie potem do syntezy, więc bez niego trafienie jest bezwartościowe.
    """

    title: str
    url: str
    content: str
    score: float = 0.0


class SearchProvider(Protocol):
    name: str

    def search(
        self,
        query: str,
        *,
        max_results: int = 5,
        topic: str | None = None,
        time_range: str | None = None,
        include_domains: list[str] | None = None,
        **kw,
    ) -> list[SearchHit]: ...

    def pobierz(self, url: str) -> str: ...


class TavilySearch:
    """Tavily - wyszukiwarka pisana pod agentów, nie pod ludzi.

    Zwraca od razu treść strony, więc jedno wywołanie zastępuje parę
    "wyszukiwarka + scraper". Klucz zostaje po stronie serwera i NIGDY nie
    trafia do promptu ani do adresu URL widocznego dla modelu.
    """

    name = "tavily"

    def __init__(self, cfg: dict):
        self.base_url = cfg.get("base_url", "https://api.tavily.com").rstrip("/")
        self.api_key_env = cfg.get("api_key_env", "TAVILY_API_KEY")
        self.api_key = os.getenv(self.api_key_env, "")
        # `basic` wystarcza i kosztuje połowę tego co `advanced`. Podnieś
        # w config.yaml, jeśli fragmenty okażą się za krótkie do syntezy.
        self.search_depth = cfg.get("search_depth", "basic")
        self.timeout = limit_czasu(int(cfg.get("timeout", 60)))

    def search(
        self,
        query: str,
        *,
        max_results: int = 5,
        topic: str | None = None,
        time_range: str | None = None,
        include_domains: list[str] | None = None,
        **kw,
    ) -> list[SearchHit]:
        if not self.api_key:
            raise RuntimeError(
                f"Brak klucza do wyszukiwarki - ustaw {self.api_key_env} w pliku .env"
            )

        body: dict = {
            "query": query,
            "max_results": max_results,
            "search_depth": self.search_depth,
        }
        # Puste pola pomijamy zamiast wysyłać null-e: API traktuje obecność
        # klucza jako włączenie filtra, więc `include_domains: []` potrafiłoby
        # odciąć wszystkie wyniki.
        if topic:
            body["topic"] = topic
        if time_range:
            body["time_range"] = time_range
        if include_domains:
            body["include_domains"] = include_domains

        r = httpx.post(
            f"{self.base_url}/search",
            headers={"Authorization": f"Bearer {self.api_key}"},
            json=body,
            timeout=self.timeout,
        )
        r.raise_for_status()
        return [
            SearchHit(
                title=item.get("title") or "(bez tytułu)",
                url=item.get("url") or "",
                content=item.get("content") or "",
                score=float(item.get("score") or 0.0),
            )
            for item in r.json().get("results", [])
            if item.get("url")
        ]

    def pobierz(self, url: str) -> str:
        """Treść jednej strony jako markdown.

        Dlaczego przez Tavily, a nie własnym httpx: żądanie wychodzi z ICH
        infrastruktury, nie z naszego kontenera. A nasz kontener widzi Ollamę,
        n8n i Giteę - pole "wklej adres strony", z którego serwer sam robi
        żądanie, byłoby zaproszeniem do wpisania adresu usługi wewnętrznej
        i obejrzenia, co tam jest (SSRF). Tutaj nie ma czego otworzyć, bo hub
        tego adresu nie dotyka.

        Gdyby kiedyś trzeba było pobierać samodzielnie: obowiązkowy jest wtedy
        filtr adresów prywatnych PO rozwiązaniu DNS - sama nazwa domeny nic
        nie mówi, bo `moja-strona.pl` może wskazywać na 127.0.0.1.
        """
        if not self.api_key:
            raise RuntimeError(
                f"Brak klucza do wyszukiwarki - ustaw {self.api_key_env} w pliku .env"
            )

        r = httpx.post(
            f"{self.base_url}/extract",
            headers={"Authorization": f"Bearer {self.api_key}"},
            # `markdown` zamiast `text`: nagłówki i listy zostają, a to po nich
            # model poznaje, gdzie kończy się oferta, a zaczyna stopka.
            json={"urls": [url], "format": "markdown"},
            timeout=self.timeout,
        )
        r.raise_for_status()
        dane = r.json()

        for wynik in dane.get("results") or []:
            tresc = (wynik.get("raw_content") or "").strip()
            if tresc:
                return tresc

        # Tavily nie zwraca błędu HTTP, gdy strona się nie otworzyła - wkłada
        # ją do `failed_results`. Bez tego apka dostałaby pusty tekst i nie
        # wiedziała, czy strona jest pusta, czy niedostępna. Najczęstszy
        # przypadek to ściana logowania: Facebook, LinkedIn, Instagram.
        powod = ""
        for nieudane in dane.get("failed_results") or []:
            powod = nieudane.get("error") or ""
            break
        raise RuntimeError(
            f"Nie udało się pobrać strony {url}"
            + (f" ({powod})" if powod else "")
            + ". Strony za logowaniem (Facebook, LinkedIn) nie dadzą się "
            "pobrać w ogóle - skopiuj z nich tekst i wklej w notatkach."
        )


class DummySearch:
    """Atrapa dla profilu demo i dla testów.

    Oddaje tyle trafień, ile poproszono, i respektuje `include_domains` -
    dzięki temu test sprawdza, że filtr po zaufanych domenach faktycznie
    dojechał do wyszukiwarki, a nie zgubił się po drodze.
    """

    name = "dummy_search"

    def __init__(self, cfg: dict | None = None):
        pass

    def search(
        self,
        query: str,
        *,
        max_results: int = 5,
        topic: str | None = None,
        time_range: str | None = None,
        include_domains: list[str] | None = None,
        **kw,
    ) -> list[SearchHit]:
        domeny = include_domains or ["example.com"]
        opis = f"atrapa wyszukiwarki, zapytanie: {query}"
        if topic:
            opis += f", temat: {topic}"
        if time_range:
            opis += f", zakres: {time_range}"

        wyniki = []
        for i in range(max_results):
            domena = domeny[i % len(domeny)]
            wyniki.append(
                SearchHit(
                    title=f"[atrapa {i + 1}] {query[:60]}",
                    url=f"https://{domena}/atrapa/{i + 1}",
                    content=f"{opis}. To jest treść zastępcza numer {i + 1}.",
                    # malejąco, żeby sortowanie po trafności miało co sortować
                    score=round(0.9 - i * 0.1, 2),
                )
            )
        return wyniki

    def pobierz(self, url: str) -> str:
        """Atrapa strony - na tyle konkretna, żeby model miał co wyciągać.

        Profil `demo` ma przeklikać całą apkę bez klucza i bez sieci, więc
        atrapa nie może zwracać pustego stringa: pusty tekst sprawdzałby
        obsługę błędu, a nie przepływ.
        """
        return (
            f"# Atrapa strony {url}\n\n"
            "## Czym się zajmujemy\n\n"
            "Pranie tapicerki samochodowej z dojazdem do klienta.\n\n"
            "## Dla kogo\n\n"
            "Kierowcy taksówek i przewozów na aplikacji, flotowcy, "
            "rodzice wożący małe dzieci.\n\n"
            "## Kontakt\n\n"
            f"{url}\n"
        )


SEARCH_REGISTRY: dict[str, type] = {
    "tavily": TavilySearch,
    "dummy_search": DummySearch,
}
