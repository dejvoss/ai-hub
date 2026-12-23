"""Implementacje LLM. Dodanie Groka to dopisanie klasy niżej i wpisu w config.yaml."""
from __future__ import annotations

import logging

import os

import httpx

from core.providers.base import limit_czasu
from core.providers.structured import StructuredMixin


log = logging.getLogger(__name__)


class OllamaLLM(StructuredMixin):
    name = "ollama"

    def __init__(self, cfg: dict):
        # OLLAMA_URL z env wygrywa z config.yaml: ten sam plik konfiguracyjny
        # jest montowany do kontenera, a tam "localhost" to sam kontener,
        # nie komputer, na którym chodzi Ollama.
        self.base_url = (
            os.getenv("OLLAMA_URL") or cfg.get("base_url", "http://localhost:11434")
        ).rstrip("/")
        # Domyślny model bierzemy z config.yaml. Tutaj tylko awaryjnie,
        # gdyby wpisu zabrakło - musi być to model, który faktycznie masz.
        self.model = cfg.get("model", "SpeakLeash/bielik-11b-v3.0-instruct:Q5_K_M")
        # Z config.yaml, jak u obrazów i wyszukiwarki. Duży model na długim
        # prompcie (synteza po pięciu źródłach) potrafi mielić dłużej niż
        # pięć minut - a wtedy limit wpisany w kod wymagał zmiany kodu.
        self.timeout = limit_czasu(int(cfg.get("timeout", 300)))
        # Okno kontekstu podajemy JAWNIE, bo Ollama bez tego bierze 4096
        # i po cichu urywa prompt - bez ostrzeżenia, bez błędu, bez śladu
        # w logu. 16384 mieści około 45 tys. znaków materiału razem ze
        # schematem; kosztuje VRAM na cache KV, więc przy mniejszej karcie
        # zmniejsz to w `config.yaml`.
        #
        # Czego to NIE naprawia: wierności cytatów. Zmierzone na qwen2.5-coder
        # i stronie firmowej, po trzy przebiegi - 4096 dało medianę 3/8,
        # 8192 zero, 16384 dwa, a przy stałym oknie długość materiału (4, 6
        # i 10 tys. znaków) nie zmieniła nic. To cecha modelu, nie okna.
        self.num_ctx = int(cfg.get("num_ctx", 16384))

    def chat(self, messages: list[dict], **kw) -> str:
        # Urwany prompt to najgorszy rodzaj awarii: wynik wygląda normalnie,
        # a model nie zobaczył połowy materiału. Nie mamy tokenizera, więc
        # liczymy z grubsza (ok. 3,5 znaku na token) - chodzi o ostrzeżenie,
        # nie o precyzję.
        okno = int(kw.get("num_ctx", self.num_ctx))
        znakow = sum(len(m.get("content") or "") for m in messages)
        if znakow / 3.5 > okno * 0.9:
            log.warning(
                "Prompt ma ~%s znaków (~%s tokenów) przy num_ctx=%s - Ollama "
                "URWIE go po cichu. Zwiększ num_ctx w config.yaml albo podaj "
                "mniej materiału.", znakow, int(znakow / 3.5), okno,
            )
        r = httpx.post(
            f"{self.base_url}/api/chat",
            json={
                "model": kw.get("model", self.model),
                "messages": messages,
                "stream": False,
                "options": {
                    "temperature": kw.get("temperature", 0.7),
                    # Okno kontekstu MUSI być podane jawnie. Ollama bez tego
                    # bierze swoje domyślne (4096 tokenów) i po cichu URYWA
                    # prompt - a 15 tys. znaków strony to około 6 tys. tokenów
                    # plus schemat odpowiedzi. Model odpowiadał więc o materiale,
                    # którego nie zobaczył do końca, i wyglądało to na zmyślanie
                    # cytatów. Żadnego ostrzeżenia w logu, żadnego błędu.
                    "num_ctx": int(kw.get("num_ctx", self.num_ctx)),
                },
                # Ollama wymusza poprawny JSON, gdy dostanie format="json"
                **({"format": "json"} if kw.get("json_mode") else {}),
            },
            timeout=kw.get("timeout", self.timeout),
        )
        r.raise_for_status()
        return r.json()["message"]["content"]


    def stream(self, prompt: str, *, system: str | None = None, **kw):
        """Zwraca kolejne kawałki odpowiedzi. Do użycia z ctx.emit()."""
        messages = ([{"role": "system", "content": system}] if system else []) + [
            {"role": "user", "content": prompt}
        ]
        import json

        with httpx.stream(
            "POST",
            f"{self.base_url}/api/chat",
            json={"model": kw.get("model", self.model), "messages": messages, "stream": True},
            timeout=kw.get("timeout", self.timeout),
        ) as r:
            r.raise_for_status()
            for line in r.iter_lines():
                if not line:
                    continue
                chunk = json.loads(line)
                piece = chunk.get("message", {}).get("content", "")
                if piece:
                    yield piece

    def complete(self, prompt: str, *, system: str | None = None, **kw) -> str:
        messages = ([{"role": "system", "content": system}] if system else []) + [
            {"role": "user", "content": prompt}
        ]
        return self.chat(messages, **kw)

    def _json_mode_kwargs(self) -> dict:
        return {"json_mode": True, "temperature": 0.0}


class OpenAICompatLLM(StructuredMixin):
    """Obsługuje OpenAI, AI/ML API, Groka, Together - wszystko, co mówi
    protokołem OpenAI. Różnica to base_url i klucz."""

    name = "openai"

    def __init__(self, cfg: dict):
        self.base_url = cfg.get("base_url", "https://api.openai.com/v1").rstrip("/")
        self.model = cfg.get("model", "gpt-4o-mini")
        # Nazwę zmiennej trzymamy przy sobie, bo to ona idzie do komunikatu
        # o błędzie. Wpisana na sztywno wysyłała po klucz OpenAI kogoś, kto
        # skonfigurował AI/ML API albo Groka - czyli dokładnie w złe miejsce.
        self.api_key_env = cfg.get("api_key_env", "OPENAI_API_KEY")
        self.api_key = os.getenv(self.api_key_env, "")
        self.timeout = limit_czasu(int(cfg.get("timeout", 120)))

    def chat(self, messages: list[dict], **kw) -> str:
        if not self.api_key:
            raise RuntimeError(f"Brak klucza API - ustaw {self.api_key_env} w pliku .env")
        r = httpx.post(
            f"{self.base_url}/chat/completions",
            headers={"Authorization": f"Bearer {self.api_key}"},
            json={
                "model": kw.get("model", self.model),
                "messages": messages,
                "temperature": kw.get("temperature", 0.7),
                **({"response_format": {"type": "json_object"}} if kw.get("json_mode") else {}),
            },
            timeout=kw.get("timeout", self.timeout),
        )
        r.raise_for_status()
        return r.json()["choices"][0]["message"]["content"]


    def stream(self, prompt: str, *, system: str | None = None, **kw):
        """Zwraca kolejne kawałki odpowiedzi. Do użycia z ctx.emit()."""
        if not self.api_key:
            raise RuntimeError(f"Brak klucza API - ustaw {self.api_key_env} w pliku .env")
        messages = ([{"role": "system", "content": system}] if system else []) + [
            {"role": "user", "content": prompt}
        ]
        import json

        with httpx.stream(
            "POST",
            f"{self.base_url}/chat/completions",
            headers={"Authorization": f"Bearer {self.api_key}"},
            json={"model": kw.get("model", self.model), "messages": messages, "stream": True},
            timeout=kw.get("timeout", self.timeout),
        ) as r:
            r.raise_for_status()
            for line in r.iter_lines():
                if not line.startswith("data: "):
                    continue
                data = line[6:]
                if data == "[DONE]":
                    break
                delta = json.loads(data)["choices"][0].get("delta", {})
                if delta.get("content"):
                    yield delta["content"]

    def complete(self, prompt: str, *, system: str | None = None, **kw) -> str:
        messages = ([{"role": "system", "content": system}] if system else []) + [
            {"role": "user", "content": prompt}
        ]
        return self.chat(messages, **kw)

    def _json_mode_kwargs(self) -> dict:
        return {"json_mode": True, "temperature": 0.0}


class EchoLLM:
    """Atrapa do testów i do pierwszego uruchomienia bez Ollamy i bez klucza.
    Dzięki niej szkielet działa od razu po `docker compose up`."""

    name = "echo"

    def __init__(self, cfg: dict | None = None):
        pass

    def chat(self, messages: list[dict], **kw) -> str:
        last = messages[-1]["content"] if messages else ""
        return f"[atrapa LLM] Otrzymałem {len(last)} znaków. Ustaw profil local lub cloud, żeby dostać prawdziwą odpowiedź.\n\n---\n{last[:400]}"

    def complete(self, prompt: str, *, system: str | None = None, **kw) -> str:
        return self.chat([{"role": "user", "content": prompt}])

    def stream(self, prompt: str, *, system: str | None = None, **kw):
        import time

        for word in self.complete(prompt, system=system).split(" "):
            time.sleep(0.02)
            yield word + " "

    def structured(self, prompt: str, *, schema, system: str | None = None, **kw):
        """Zwraca poprawny obiekt wypełniony zaślepkami - żeby profil demo
        pozwalał przeklikać także apki zwracające struktury."""
        from core.providers.structured import stub_instance

        return stub_instance(schema)


LLM_REGISTRY = {
    "ollama": OllamaLLM,
    "openai": OpenAICompatLLM,
    "echo": EchoLLM,
}
