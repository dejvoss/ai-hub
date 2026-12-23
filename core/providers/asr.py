"""Implementacje transkrypcji."""
from __future__ import annotations

import logging
import os
import threading
from pathlib import Path

import httpx

from core.providers.base import Transcript, limit_czasu

log = logging.getLogger(__name__)


def _wybierz_urzadzenie(zadane: str) -> str:
    """Rozstrzyga "auto" na 'cuda' albo 'cpu'. Inne wartości przepuszcza.

    Wcześniej o karcie decydował OBRAZ dockerowy (zmienną środowiskową), a poza
    kontenerem - przez ./start.sh, czyli tak, jak uruchamia się huba na własnej
    maszynie - nie decydował nikt i zostawał wpisany na sztywno procesor.
    Na komputerze z kartą to kilkanaście razy wolniejsza transkrypcja.
    """
    if zadane != "auto":
        return zadane
    try:
        import ctranslate2  # przychodzi razem z faster-whisper

        if ctranslate2.get_cuda_device_count() > 0:
            return "cuda"
    except Exception:
        log.debug("Nie udało się sprawdzić karty - zostaję na CPU", exc_info=True)
    return "cpu"


def komunikat_importu(e: ImportError) -> str:
    """Tłumaczy nieudany import faster-whisper na zdanie po polsku.

    Dwa różne przypadki, wcześniej zlane w jeden komunikat:

    * brak samego faster-whisper - to konfiguracja, nie awaria, bo biblioteka
      jest opcjonalna (waży kilkaset megabajtów, a obraz CPU jej nie potrzebuje);
    * brak czegoś, czego ON potrzebuje - i to jest właśnie ten cichy przypadek.
      faster-whisper 1.1.0 importuje `requests`, ale go nie deklaruje: liczył,
      że przyjdzie z huggingface_hub. Hub w wersji 1.x przesiadł się na httpx
      i zależność zniknęła. Rada "zainstaluj faster-whisper" wysyłała wtedy
      człowieka po coś, co już ma - i to jest gorsze niż brak rady.
    """
    brakuje = getattr(e, "name", "") or ""
    if brakuje and brakuje != "faster_whisper":
        return (
            f"faster-whisper jest zainstalowany, ale brakuje mu pakietu "
            f"'{brakuje}'. Zainstaluj go (`uv pip install {brakuje}`) albo "
            "przebuduj obraz - profil 'cloud' liczy przez API i tego nie wymaga."
        )
    return (
        "Transkrypcja lokalna wymaga pakietu faster-whisper, którego nie ma "
        "w tym środowisku. Zainstaluj go (`uv pip install faster-whisper==1.1.0`) "
        "albo przełącz profil na 'cloud', gdzie liczy API."
    )


def komunikat_cuda(e: Exception) -> str | None:
    """Tłumaczy awarię karty na zdanie mówiące, CO zrobić. None = to nie o kartę.

    "CUDA failed with error no CUDA-capable device is detected" znaczy trzy
    różne rzeczy, a każda ma inną kurację. Rozstrzyga je stan pliku urządzenia,
    nie treść wyjątku - bo treść jest we wszystkich trzech ta sama:

    * pliku /dev/nvidia0 nie ma wcale - kontener wystartował bez karty (obraz
      CPU albo compose bez sekcji `devices`). To konfiguracja.
    * plik jest, ale nie da się go otworzyć - kontener DOSTAŁ kartę przy starcie
      i STRACIŁ ją w locie. Nic nie jest zepsute w kodzie: robi to
      `systemctl daemon-reload` na hoście (woła go choćby snapd przy
      aktualizacji), który przepisuje działającym kontenerom uprawnienia do
      urządzeń i wycina z nich /dev/nvidia*. Kuracja to restart kontenera.
      Trafiło się po siedmiu godzinach pracy huba - a komunikat po angielsku
      sugerował, że karty nie ma w maszynie.
    * plik jest i otwiera się - to już inny przypadek (np. sterownik podmieniony
      pod działającym kontenerem). Zostawiamy oryginalną treść, bo nasza
      podpowiedź byłaby zgadywaniem.
    """
    if "CUDA" not in str(e) and "cuda" not in str(e):
        return None

    wezel = Path("/dev/nvidia0")
    w_kontenerze = Path("/.dockerenv").exists()
    if not wezel.exists():
        gdzie = (
            "Kontener nie dostał karty - sprawdź, czy wstał z profilu `local` "
            "(obraz GPU), a nie z obrazu CPU."
            if w_kontenerze
            else "Ta maszyna nie widzi karty NVIDIA - sprawdź `nvidia-smi`."
        )
        return (
            "Transkrypcja ma liczyć na karcie, ale karty tu nie ma "
            f"(brak /dev/nvidia0). {gdzie} Alternatywa: HUB_WHISPER_DEVICE=cpu "
            "wymusza procesor, a profil 'cloud' liczy przez API."
        )

    try:
        with wezel.open("rb"):
            pass
    except PermissionError:
        return (
            "Hub stracił dostęp do karty w trakcie działania - urządzenie "
            "/dev/nvidia0 jest widoczne, ale zamknięte na klucz. Tak wygląda "
            "skutek `systemctl daemon-reload` na hoście (robi to np. snapd "
            "przy aktualizacji): systemd odbiera działającym kontenerom prawa "
            "do urządzeń. Karta jest sprawna, nic nie trzeba naprawiać - "
            "wystarczy zrestartować kontener huba "
            "(`docker restart ai-hub-local`)."
        )
    except OSError:
        # Zajęte, chwilowo niedostępne - nie nasz przypadek, nie zgadujemy.
        pass
    return None


def _powod_braku_dzwieku(rodzaje: set[str]) -> str | None:
    """Czy z pliku o TAKICH strumieniach da się cokolwiek przepisać.

    Wydzielone z odczytu pliku, żeby dało się to sprawdzić testem bez
    instalowania PyAV - w obrazie CPU go nie ma, bo przychodzi dopiero
    z faster-whisper.
    """
    if "audio" in rodzaje:
        return None
    if "video" in rodzaje:
        return (
            "W tym pliku jest obraz, ale NIE MA ścieżki dźwiękowej - "
            "nie ma czego przepisać. Najczęstszy przypadek to nagranie ekranu: "
            "systemowy rejestrator (także ten w GNOME) domyślnie nagrywa bez "
            "dźwięku i trzeba mu go włączyć osobno. Nagraj ponownie z dźwiękiem "
            "albo wyślij plik, w którym słychać mowę."
        )
    return (
        "Nie znalazłem w tym pliku ani dźwięku, ani obrazu. Sprawdź, czy to na "
        "pewno nagranie i czy wysyłanie nie przerwało się w połowie."
    )


def sprawdz_dzwiek(path: str) -> str | None:
    """Zwraca powód po polsku albo None, gdy plik nadaje się do transkrypcji.

    Bez tego faster-whisper wywala się w środku PyAV na `IndexError: tuple
    index out of range` - to jest wyjątek z pętli po strumieniach, który
    użytkownikowi nie mówi ABSOLUTNIE nic o tym, że wysłał niemy film.
    Sprawdzamy sami, bo wiemy, o co pytamy.
    """
    try:
        import av  # przychodzi razem z faster-whisper
    except ImportError:
        return None  # nie umiemy sprawdzić - niech spróbuje sam provider

    try:
        with av.open(path) as kontener:
            rodzaje = {s.type for s in kontener.streams}
    except Exception as e:
        return (
            f"Nie udało się otworzyć tego pliku ({type(e).__name__}). "
            "Sprawdź, czy to nagranie audio albo wideo i czy wysyłanie "
            "nie przerwało się w połowie."
        )
    return _powod_braku_dzwieku(rodzaje)


class WhisperLocal:
    """faster-whisper na Twoim sprzęcie. Model ładowany leniwie - żeby hub
    startował w sekundę, a nie po pobraniu wag."""

    name = "whisper_local"

    def __init__(self, cfg: dict):
        # `model_size` zostaje jako stara nazwa, żeby nie wywrócić czyjegoś
        # config.yaml sprzed zmiany.
        self.model_size = cfg.get("model") or cfg.get("model_size") or "base"
        self._lock = threading.Lock()
        # Kolejność: zmienna środowiskowa (obraz dockerowy ustawia ją wprost),
        # potem config.yaml, a "auto" rozstrzygamy sami.
        self.device = _wybierz_urzadzenie(
            os.getenv("HUB_WHISPER_DEVICE") or cfg.get("device", "auto")
        )
        self.compute_type = (
            os.getenv("HUB_WHISPER_COMPUTE")
            or cfg.get("compute_type")
            or ("float16" if self.device == "cuda" else "int8")
        )
        self._model = None
        self._loaded_size: str | None = None

    def _load(self, size: str | None = None):
        """Trzyma JEDEN model naraz. Zmiana rozmiaru przeładowuje.

        Słownik "rozmiar → model" byłby szybszy przy przełączaniu, ale large-v3
        to około 3 GB - dwa takie w pamięci naraz to gorszy problem niż kilka
        sekund na przeładowanie.
        """
        size = size or self.model_size
        with self._lock:
            if self._model is None or self._loaded_size != size:
                try:
                    from faster_whisper import WhisperModel  # import tu, nie na górze
                except ImportError as e:
                    raise RuntimeError(komunikat_importu(e)) from e

                try:
                    self._model = WhisperModel(
                        size, device=self.device, compute_type=self.compute_type
                    )
                except RuntimeError as e:
                    # Surowa treść z ctranslate2 jest po angielsku i brzmi jak
                    # "nie masz karty" także wtedy, gdy karta jest sprawna.
                    rada = komunikat_cuda(e)
                    if rada:
                        raise RuntimeError(rada) from e
                    raise
                self._loaded_size = size
            return self._model

    def transcribe(self, path: str, *, language: str | None = None, **kw) -> Transcript:
        # Zanim załadujemy model na kartę: czy w pliku w ogóle jest dźwięk.
        powod = sprawdz_dzwiek(path)
        if powod:
            raise RuntimeError(powod)
        model = self._load(kw.get("model"))
        segments, info = model.transcribe(path, language=language, vad_filter=True)
        segs = [
            {"start": s.start, "end": s.end, "text": s.text.strip()} for s in segments
        ]
        return Transcript(
            text=" ".join(s["text"] for s in segs).strip(),
            language=getattr(info, "language", language),
            segments=segs,
        )


class OpenAIASR:
    """Transkrypcja przez API zgodne z OpenAI. Obsługuje też Groqa - patrz niżej."""

    name = "openai_asr"

    # Domyślne wartości jako pola klasy, żeby podklasa podmieniała trzy linie,
    # a nie przepisywała konstruktora.
    base_url_default = "https://api.openai.com/v1"
    model_default = "whisper-1"
    api_key_env_default = "OPENAI_API_KEY"

    def __init__(self, cfg: dict):
        self.base_url = cfg.get("base_url", self.base_url_default).rstrip("/")
        self.model = cfg.get("model", self.model_default)
        self.api_key_env = cfg.get("api_key_env", self.api_key_env_default)
        self.api_key = os.getenv(self.api_key_env, "")

    def transcribe(self, path: str, *, language: str | None = None, **kw) -> Transcript:
        if not self.api_key:
            raise RuntimeError(f"Brak klucza API - ustaw {self.api_key_env} w pliku .env")
        # Ta sama bramka co lokalnie: niemy plik odrzucamy PRZED wysłaniem go
        # do API, bo zapłacimy za żądanie i dostaniemy cudzy komunikat błędu.
        # W obrazie CPU nie ma PyAV, więc tam sprawdzenie milczy i nie szkodzi.
        powod = sprawdz_dzwiek(path)
        if powod:
            raise RuntimeError(powod)
        p = Path(path)
        with p.open("rb") as f:
            data = {
                "model": kw.get("model") or self.model,
                # Bez verbose_json odpowiedź to sam tekst, BEZ segmentów - a wtedy
                # przełącznik "napisy .srt" w transkryptorze oddawał pusty plik
                # i nikt tego nie widział, bo zadanie kończyło się sukcesem.
                "response_format": "verbose_json",
            }
            if language:
                data["language"] = language
            r = httpx.post(
                f"{self.base_url}/audio/transcriptions",
                headers={"Authorization": f"Bearer {self.api_key}"},
                files={"file": (p.name, f)},
                data=data,
                # 600 s na odpowiedź, bo długie nagranie mieli się długo -
                # ale na samo połączenie dalej dziesięć sekund.
                timeout=limit_czasu(600),
            )
        r.raise_for_status()
        odp = r.json()

        # Do SRT potrzebne są tylko trzy pola; reszta (tokeny, temperatura,
        # prawdopodobieństwa) tylko rozdymałaby artefakt.
        segmenty = [
            {"start": float(s.get("start", 0.0)),
             "end": float(s.get("end", 0.0)),
             "text": s.get("text", "")}
            for s in odp.get("segments") or []
        ]
        return Transcript(
            text=odp.get("text", ""),
            # Język wykryty przez model bije ten z formularza: przy "wykryj
            # automatycznie" formularz nie przysyła żadnego.
            language=odp.get("language") or language,
            segments=segmenty,
        )


class GroqASR(OpenAIASR):
    """Whisper u Groqa. Ten sam protokół, więc cała różnica to trzy domyślne
    wartości - osobna nazwa jest po to, żeby profil w config.yaml mówił wprost,
    czyj to model, i żeby zgadzało się to w metadanych wyniku.

    Uwaga na rozmiar pliku: Groq przyjmuje wyraźnie mniej niż limit uploadu
    huba (HUB_MAX_UPLOAD_MB, domyślnie 500). Duże nagranie trzeba pociąć albo
    puścić lokalnym Whisperem.
    """

    name = "groq_asr"

    base_url_default = "https://api.groq.com/openai/v1"
    # turbo: szybszy i tańszy od large-v3, nadal wielojęzyczny. Wersję
    # dokładniejszą wybierasz w config.yaml, nie w kodzie.
    model_default = "whisper-large-v3-turbo"
    api_key_env_default = "GROQ_API_KEY"


class DummyASR:
    """Atrapa - pozwala przeklikać cały przepływ bez modelu i bez klucza."""

    name = "dummy"

    def __init__(self, cfg: dict | None = None):
        pass

    def transcribe(self, path: str, *, language: str | None = None, **kw) -> Transcript:
        size = Path(path).stat().st_size if Path(path).exists() else 0
        # Atrapa oddaje też segmenty ze znacznikami czasu, bo bez nich nie dałoby
        # się w demie wybrać wyniku jako napisów ani podać ich dalej do tłumacza.
        segments = [
            {"start": 0.0, "end": 3.5,
             "text": f"[atrapa transkrypcji] Plik przyjęty poprawnie ({size} bajtów)."},
            {"start": 3.5, "end": 8.0,
             "text": "Ustaw profil local (faster-whisper) albo cloud (klucz API), "
                     "żeby dostać prawdziwy tekst."},
            {"start": 8.0, "end": 12.0,
             "text": "Ten wynik możesz przekazać dalej - po to jest przycisk pod nim."},
        ]
        return Transcript(
            text=" ".join(s["text"] for s in segments),
            language=language or "pl",
            segments=segments,
        )


ASR_REGISTRY = {
    "whisper_local": WhisperLocal,
    "openai_asr": OpenAIASR,
    "groq_asr": GroqASR,
    "dummy": DummyASR,
}
