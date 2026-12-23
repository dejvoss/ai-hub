"""Test apek przeniesionych z poprzedniej wersji. Uruchom: python test_apps.py

Sprawdza to, co przy przenoszeniu najłatwiej zepsuć: format napisów,
łańcuch transkrypcja → napisy → tłumaczenie, dwuetapową kolorowankę
i pobieranie wyników, które są plikami (a nie tekstem).

Wszystko na profilu demo, więc bez Ollamy, bez kluczy i bez wydawania grosza.
"""
from __future__ import annotations

import io
import os
import pathlib
import re
import sys
import tempfile
import time

# Uruchamiane jako zwykły skrypt (python tests/test_x.py), więc katalog projektu
# trzeba dołożyć do ścieżki samemu - inaczej "from main import app" nie zadziała.
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

os.environ["HUB_SKIP_ENV_FILE"] = "1"   # suita nie czyta Twojego .env
os.environ.setdefault("HUB_PROFILE", "demo")
os.environ.setdefault("HUB_DATA_DIR", tempfile.mkdtemp(prefix="hub-apps-test-"))
os.environ.setdefault("HUB_DEV_LOGIN", "1")
os.environ.setdefault("HUB_DEFAULT_QUOTA", "50")
os.environ.setdefault("HUB_ADMIN_EMAILS", "")

from fastapi.testclient import TestClient  # noqa: E402

from core.db import session_scope  # noqa: E402
from main import app  # noqa: E402

ok = 0
fail = 0


def check(label: str, cond: bool, detail: str = "") -> None:
    global ok, fail
    if cond:
        ok += 1
        print(f"  OK   {label}")
    else:
        fail += 1
        print(f"  BŁĄD {label} {detail}")


def wait_for_job(client: TestClient, html: str, tries: int = 60) -> str:
    m = re.search(r'hx-get="/jobs/([a-f0-9]+)"', html)
    if not m:
        return html
    job_id = m.group(1)
    for _ in range(tries):
        r = client.get(f"/jobs/{job_id}")
        if 'data-job="w-toku"' not in r.text:
            return r.text
        time.sleep(0.25)
    return r.text


def artifact_id(html: str) -> str | None:
    m = re.search(r"/artifacts/([a-f0-9]+)", html)
    return m.group(1) if m else None


SRT_PRZYKLAD = """1
00:00:01,000 --> 00:00:04,000
Dzień dobry, zaczynamy.

2
00:00:04,500 --> 00:00:09,250
To jest druga kwestia w tym nagraniu.
"""


def main() -> int:
    print("\n1. Wszystkie apki się ładują")
    from core.registry import load_apps

    apps = load_apps()
    for slug in ("transcriber", "copywriter", "yt-seo", "yt-shorts",
                 "subtitles", "color-scenes", "color-book"):
        check(f"apka '{slug}' widoczna", slug in apps, str(sorted(apps)))

    print("\n1a. Wybór modelu bierze się z providera, którego apka używa")
    # Transkryptor liczy Whisperem, więc lista modeli nie może pochodzić
    # z katalogu LLM-a - inaczej formularz proponuje modele, których ta apka
    # nigdy nie uruchomi.
    from core.config import Settings

    # Settings czyta HUB_PROFILE ze środowiska, więc na czas budowy podstawiamy
    # profil testowy - inaczej wziąłby "demo" i nie znalazł go w tym słowniku.
    poprzedni = os.environ["HUB_PROFILE"]
    os.environ["HUB_PROFILE"] = "probny"
    s = Settings({
        "profile": "probny",
        "profiles": {"probny": {"llm": "ollama", "asr": "whisper_local",
                                "images": "aiml_images", "allow_model_choice": True}},
        "providers": {
            "ollama": {"model": "bielik", "models": ["bielik", "qwen"]},
            "whisper_local": {"model": "base", "models": ["tiny", "base", "large-v3"]},
            "aiml_images": {"model": "gemini"},
        },
    })
    check("apka ASR dostaje rozmiary Whispera",
          [m["id"] for m in s.models_for(s.provider_for("asr"))] == ["tiny", "base", "large-v3"])
    check("apka LLM dostaje modele językowe",
          [m["id"] for m in s.models_for(s.provider_for("llm"))] == ["bielik", "qwen"])
    check("apka od obrazków nie dostaje żadnej listy",
          s.models_for(s.provider_for("images")) == [])
    check("model LLM-a nie przechodzi walidacji w apce ASR",
          not s.model_allowed("bielik", s.provider_for("asr")))
    check("rozmiar Whispera przechodzi w apce ASR",
          s.model_allowed("large-v3", s.provider_for("asr")))
    # Bez tego formularz nie zaznacza nic i przeglądarka bierze pierwszą pozycję
    # z listy - czyli tiny, najgorszy z możliwych domyślnych.
    check("apka ASR ma zaznaczony model domyślny",
          s.default_model(s.provider_for("asr")) == "base",
          repr(s.default_model(s.provider_for("asr"))))
    os.environ["HUB_PROFILE"] = poprzedni

    for slug, uses in (("transcriber", "asr"), ("yt-seo", "llm"), ("subtitles", "llm"),
                       ("color-scenes", "llm"), ("color-book", "images")):
        check(f"'{slug}' deklaruje uses={uses}", apps[slug].uses == uses, apps[slug].uses)

    print("\n1c2. Brak faster-whisper to komunikat, nie ModuleNotFoundError")
    # Pakiet jest opcjonalny (obraz CPU i profil demo go nie potrzebują), więc
    # jego brak to konfiguracja, nie awaria - i użytkownik ma dostać zdanie.
    import builtins

    from core.providers.asr import WhisperLocal

    prawdziwy_import = builtins.__import__

    def bez_whispera(nazwa, *a, **kw):
        if nazwa.startswith("faster_whisper"):
            raise ImportError("udawany brak pakietu")
        return prawdziwy_import(nazwa, *a, **kw)

    builtins.__import__ = bez_whispera
    try:
        WhisperLocal({"model": "base", "device": "cpu"}).transcribe("/nieistotne.wav")
        check("brak pakietu zgłoszony po ludzku", False, "nie podniósł wyjątku")
    except RuntimeError as e:
        check("brak pakietu zgłoszony po ludzku", "faster-whisper" in str(e), str(e)[:80])
        check("podpowiada obie drogi wyjścia",
              "install" in str(e) and "cloud" in str(e), str(e)[:120])
    except Exception as e:
        check("brak pakietu zgłoszony po ludzku", False, f"{type(e).__name__}: {e}")
    finally:
        builtins.__import__ = prawdziwy_import

    print("\n1c. Whisper sam wybiera kartę albo procesor")
    from core.providers.asr import _wybierz_urzadzenie

    check("wpisane wprost 'cpu' zostaje", _wybierz_urzadzenie("cpu") == "cpu")
    check("wpisane wprost 'cuda' zostaje", _wybierz_urzadzenie("cuda") == "cuda")
    # Na maszynie bez karty (albo bez faster-whisper) 'auto' musi zejść na CPU,
    # a nie wysypać zadania - to samo dotyczy obrazu CPU w chmurze.
    check("'auto' daje cuda albo cpu, nigdy wyjątek",
          _wybierz_urzadzenie("auto") in ("cuda", "cpu"),
          _wybierz_urzadzenie("auto"))

    print("\n1c2. Awaria karty mówi, CO zrobić")
    # Trzy różne przyczyny dają z ctranslate2 jedno i to samo zdanie po
    # angielsku. Podstawiamy plik urządzenia, bo suita ma przechodzić tak samo
    # na maszynie z kartą i bez niej.
    import io

    from core.providers import asr as modul_asr

    prawdziwy_path = modul_asr.Path

    class _Wezel:
        def __init__(self, jest, otwiera):
            self._jest, self._otwiera = jest, otwiera

        def exists(self):
            return self._jest

        def open(self, tryb="rb"):
            if not self._otwiera:
                raise PermissionError(1, "Operation not permitted")
            return io.BytesIO(b"")

    def _podstaw(jest, otwiera):
        def fabryka(sciezka):
            if "nvidia0" in str(sciezka):
                return _Wezel(jest, otwiera)
            return prawdziwy_path(sciezka)

        return fabryka

    blad_cuda = RuntimeError("CUDA failed with error no CUDA-capable device is detected")
    try:
        modul_asr.Path = _podstaw(jest=True, otwiera=False)
        rada = modul_asr.komunikat_cuda(blad_cuda) or ""
        check("karta odebrana w locie: radzi restart kontenera",
              "restart" in rada.lower() and "docker restart" in rada, rada[:90])

        modul_asr.Path = _podstaw(jest=False, otwiera=False)
        rada = modul_asr.komunikat_cuda(blad_cuda) or ""
        check("karty nie ma wcale: inna rada niż restart",
              "nvidia0" in rada and "HUB_WHISPER_DEVICE=cpu" in rada, rada[:90])

        modul_asr.Path = _podstaw(jest=True, otwiera=True)
        check("karta sprawna: nie zgadujemy, zostaje oryginał",
              modul_asr.komunikat_cuda(blad_cuda) is None)

        check("wyjątek nie o karcie przechodzi bez zmian",
              modul_asr.komunikat_cuda(RuntimeError("Podaj transkrypt.")) is None)
    finally:
        modul_asr.Path = prawdziwy_path

    print("\n1b. Plik .env jest czytany poza Dockerem")
    # W kontenerze robi to compose. Poza nim nie robił tego nikt: klucze API
    # z .env nie działały, a hub nie widział HUB_DEV_LOGIN i odmawiał startu.
    import pathlib

    from core.config import load_env_file

    tmp = pathlib.Path(os.environ["HUB_DATA_DIR"]) / "probny.env"
    tmp.write_text(
        "# komentarz\n"
        "PROBNY_KLUCZ=wartosc-z-pliku\n"
        "PROBNY_W_CUDZYSLOWIE=\"w cudzyslowie\"\n"
        "PROBNY_JUZ_USTAWIONY=wartosc-z-pliku\n"
        "linia-bez-znaku-rownosci\n",
        encoding="utf-8",
    )
    os.environ["PROBNY_JUZ_USTAWIONY"] = "wartosc-ze-srodowiska"
    os.environ.pop("HUB_SKIP_ENV_FILE", None)
    ile = load_env_file(tmp)

    check("wartość z pliku trafiła do środowiska",
          os.environ.get("PROBNY_KLUCZ") == "wartosc-z-pliku",
          os.environ.get("PROBNY_KLUCZ", ""))
    check("cudzysłowy zdjęte",
          os.environ.get("PROBNY_W_CUDZYSLOWIE") == "w cudzyslowie",
          os.environ.get("PROBNY_W_CUDZYSLOWIE", ""))
    check("środowisko wygrywa z plikiem (jak -e w Dockerze)",
          os.environ.get("PROBNY_JUZ_USTAWIONY") == "wartosc-ze-srodowiska",
          os.environ.get("PROBNY_JUZ_USTAWIONY", ""))
    check("śmieciowe linie pominięte", ile == 2, str(ile))

    os.environ["HUB_SKIP_ENV_FILE"] = "1"
    check("wyłącznik działa (testy nie czytają Twojego .env)", load_env_file(tmp) == 0)

    print("\n1b2. Warstwy: .env.<profil> nad wspólnym .env")
    # Jeden plik nie pomieści ustawień maszyny roboczej i serwera naraz -
    # profil rozstrzyga, co wygrywa, a wspólny .env trzyma to, co niezmienne.
    from core.config import load_env

    katalog = pathlib.Path(os.environ["HUB_DATA_DIR"]) / "warstwy"
    katalog.mkdir(exist_ok=True)
    (katalog / ".env").write_text(
        "HUB_PROFILE=local\nPROBA_WSPOLNA=z-env\nPROBA_SPORNA=z-env\n", encoding="utf-8")
    (katalog / ".env.local").write_text(
        "PROBA_SPORNA=z-profilu\nPROBA_PROFILOWA=tak\n", encoding="utf-8")
    (katalog / ".env.cloud").write_text("PROBA_SPORNA=z-chmury\n", encoding="utf-8")

    for k in ("HUB_PROFILE", "PROBA_WSPOLNA", "PROBA_SPORNA", "PROBA_PROFILOWA"):
        os.environ.pop(k, None)
    os.environ.pop("HUB_SKIP_ENV_FILE", None)

    wczytane = load_env(katalog)
    check("plik profilu czytany przed wspólnym", wczytane == [".env.local", ".env"], str(wczytane))
    check("wartość spoza profilu bierze się z .env",
          os.environ.get("PROBA_WSPOLNA") == "z-env", os.environ.get("PROBA_WSPOLNA", ""))
    check("profil nadpisuje wspólny .env",
          os.environ.get("PROBA_SPORNA") == "z-profilu", os.environ.get("PROBA_SPORNA", ""))

    # Profil ze środowiska (tak robi compose) bije ten z pliku.
    for k in ("HUB_PROFILE", "PROBA_SPORNA"):
        os.environ.pop(k, None)
    os.environ["HUB_PROFILE"] = "cloud"
    load_env(katalog)
    check("HUB_PROFILE ze środowiska wybiera plik profilu",
          os.environ.get("PROBA_SPORNA") == "z-chmury", os.environ.get("PROBA_SPORNA", ""))

    # Brak pliku profilu nie jest błędem - zostaje sam .env.
    for k in ("HUB_PROFILE", "PROBA_SPORNA"):
        os.environ.pop(k, None)
    os.environ["HUB_PROFILE"] = "nieistniejacy"
    wczytane = load_env(katalog)
    check("brak pliku profilu nie przeszkadza", wczytane == [".env"], str(wczytane))
    check("działa sam wspólny .env", os.environ.get("PROBA_SPORNA") == "z-env")

    # Bez HUB_PROFILE gdziekolwiek profil bierze się z config.yaml - i wtedy
    # jego plik też musi się wczytać. Inaczej hub działałby na profilu, którego
    # pliku nikt nie przeczytał, a różnicy nie dałoby się zauważyć z zewnątrz.
    for k in ("HUB_PROFILE", "PROBA_SPORNA"):
        os.environ.pop(k, None)
    (katalog / ".env").write_text("PROBA_WSPOLNA=z-env\n", encoding="utf-8")
    (katalog / ".env.demo").write_text("PROBA_SPORNA=z-demo\n", encoding="utf-8")
    wczytane = load_env(katalog)
    check("profil z config.yaml wciąga swój plik",
          wczytane == [".env.demo", ".env"], str(wczytane))
    check("wartość z pliku profilu zadziałała",
          os.environ.get("PROBA_SPORNA") == "z-demo", os.environ.get("PROBA_SPORNA", ""))

    os.environ["HUB_SKIP_ENV_FILE"] = "1"
    os.environ["HUB_PROFILE"] = "demo"

    print("\n2. Format SRT (core/srt.py)")
    from core.srt import from_segments, parse, render

    cues = parse(SRT_PRZYKLAD)
    check("rozłożone dwa wpisy", len(cues) == 2, str(cues))
    check("czasy przepisane wiernie", cues[1].start == "00:00:04,500", str(cues[1]))
    check("złożenie wraca do tej samej treści", parse(render(cues)) == cues)

    # pliki z sieci bywają numerowane od zera albo z dziurami, a milisekundy
    # oddzielone kropką - jedno i drugie ma wyjść znormalizowane
    dziurawy = "7\n00:00:01.000 --> 00:00:02.000\nA\n\n99\n00:00:03,000 --> 00:00:04,000\nB"
    poprawione = parse(dziurawy)
    check("numeracja liczona od nowa", [c.index for c in poprawione] == [1, 2])
    check("kropka zamieniona na przecinek", poprawione[0].start == "00:00:01,000")

    srt = from_segments([{"start": 0.0, "end": 1.5, "text": " test "}])
    check("segmenty Whispera → SRT", "00:00:00,000 --> 00:00:01,500" in srt, srt)

    client = TestClient(app)
    client.post("/login", data={"email": "anna@firma.pl"}, follow_redirects=True)

    print("\n3. Transkryptor umie oddać napisy")
    r = client.post(
        "/apps/transcriber/run",
        files={"file": ("wyklad.mp3", io.BytesIO(b"fake audio"), "audio/mpeg")},
        data={"language": "pl", "format": "srt"},
    )
    html = wait_for_job(client, r.text)
    check("zadanie się udało", "Nie udało się" not in html, html[:200])
    # Jinja escapuje ">" w strzałce, więc szukamy znacznika czasu, nie "-->"
    check("wynik wygląda jak SRT", "00:00:00,000" in html, html[:200])
    check("hub proponuje przekazanie do tłumacza", "Tłumacz" in html, html[:400])
    check("jest przycisk pobrania pliku", "/download" in html, html[:400])

    napisy_id = artifact_id(html)
    check("powstał artefakt", napisy_id is not None)

    print("\n4. Pobieranie pliku")
    r = client.get(f"/artifacts/{napisy_id}/download")
    check("plik się pobiera", r.status_code == 200, f"({r.status_code})")
    check("to treść napisów", b"-->" in r.content, r.content[:80])
    check("nazwa pliku z rozszerzeniem .srt",
          ".srt" in r.headers.get("content-disposition", ""),
          r.headers.get("content-disposition", ""))

    print("\n5. Tłumaczenie napisów (wklejony plik)")
    r = client.post(
        "/apps/subtitles/run",
        data={"srt": SRT_PRZYKLAD, "language": "English"},
    )
    html = wait_for_job(client, r.text)
    check("tłumaczenie się udało", "Nie udało się" not in html, html[:300])
    tlumaczenie_id = artifact_id(html)
    r = client.get(f"/artifacts/{tlumaczenie_id}/download")
    check("przetłumaczony plik do pobrania", r.status_code == 200)
    wynik = r.content.decode("utf-8")
    check("czasy przetrwały tłumaczenie",
          "00:00:04,500 --> 00:00:09,250" in wynik, wynik[:200])
    check("liczba wpisów bez zmian", len(parse(wynik)) == 2, wynik[:200])

    print("\n5b. Zgubiony wpis zostaje w oryginale, nie znika")
    # Model potrafi oddać paczkę krótszą, niż dostał. Napisy z jedną
    # nieprzetłumaczoną kwestią są użyteczne, z dziurą w osi czasu nie.
    from apps.subtitles.app import CHUNK_SIZE, _translate_chunk

    class UlomnyLLM:
        name = "ulomny"

        def structured(self, prompt, *, schema, system=None, **kw):
            # oddaje tylko pierwszy wpis z paczki
            return schema.model_validate(
                {"cues": [{"index": 1, "start": "00:00:01,000",
                           "end": "00:00:04,000", "text": "Good morning."}]}
            )

    class FalszywyCtx:
        llm = UlomnyLLM()

    wynik = _translate_chunk(FalszywyCtx(), parse(SRT_PRZYKLAD), "English")
    check("wpis oddany przez model jest przetłumaczony",
          wynik[0].text == "Good morning.", str(wynik[0]))
    check("wpis pominięty przez model zostaje po polsku",
          wynik[1].text == "To jest druga kwestia w tym nagraniu.", str(wynik[1]))
    check("żaden wpis nie zniknął", len(wynik) == 2, str(wynik))

    duzo = "\n\n".join(
        f"{i}\n00:00:{i:02d},000 --> 00:00:{i + 1:02d},000\nlinia {i}"
        for i in range(1, 86)
    )
    check("długi film dzielony na paczki",
          len(parse(duzo)) == 85 and (85 + CHUNK_SIZE - 1) // CHUNK_SIZE == 3,
          f"CHUNK_SIZE={CHUNK_SIZE}")

    print("\n6. Napisy z pliku, nie z pola tekstowego")
    r = client.post(
        "/apps/subtitles/run",
        files={"file": ("film.srt", io.BytesIO(SRT_PRZYKLAD.encode("utf-8")), "text/plain")},
        data={"srt": "", "language": "German"},
    )
    html = wait_for_job(client, r.text)
    check("plik .srt przyjęty", "Nie udało się" not in html, html[:300])

    print("\n7. Puste wejście to czytelny błąd, nie traceback")
    # "to nie są napisy" NIE jest już błędem - tłumacz potraktuje to jak zwykły
    # tekst i przetłumaczy. Błędem jest dopiero brak jakiegokolwiek wejścia.
    r = client.post("/apps/subtitles/run", data={"srt": "   ", "language": "English"})
    html = wait_for_job(client, r.text)
    check("komunikat po ludzku", "Wklej tekst albo wgraj plik" in html, html[:300])
    check("próba wróciła na licznik", "Próba została zwrócona" in html, html[:300])
    check("nie ma traceback w UI", "Traceback" not in html)

    # Tekst bez znaczników czasu nie jest awarią, tylko drugim trybem pracy.
    r = client.post("/apps/subtitles/run",
                    data={"srt": "to nie są napisy", "language": "English"})
    html = wait_for_job(client, r.text)
    check("tekst bez czasów jest tłumaczony, nie odrzucany",
          "Nie udało się" not in html, html[:300])

    print("\n8. Shorty i momenty 'aha'")
    for tryb, tytul in (("shorts", "Propozycje Shortów"), ("aha", "Momenty")):
        r = client.post(
            "/apps/yt-shorts/run",
            data={"transcript": "[00:10] Coś ciekawego. [01:20] Coś jeszcze.", "tryb": tryb},
        )
        html = wait_for_job(client, r.text)
        check(f"tryb '{tryb}' zwrócił wynik", tytul in html, html[:300])

    print("\n9. Kolorowanka: sceny → album")
    r = client.post(
        "/apps/color-scenes/run",
        data={"story": "Zora pojechała nad morze i biegała po plaży.",
              "hero": "Zora, pies", "count": "3"},
    )
    html = wait_for_job(client, r.text)
    check("sceny wygenerowane", "Nie udało się" not in html, html[:300])
    check("hub proponuje album", "Wyślij do: Kolorowanka: album PDF" in html, html[:500])
    sceny_id = artifact_id(html)

    r = client.get(f"/apps/color-book?from_artifact={sceny_id}")
    check("sceny wstawione do formularza albumu",
          r.status_code == 200 and "|" in r.text, f"({r.status_code})")

    png = io.BytesIO()
    from PIL import Image

    Image.new("RGB", (64, 64), "white").save(png, format="PNG")
    png.seek(0)
    r = client.post(
        "/apps/color-book/run",
        files={"reference": ("zora.png", png, "image/png")},
        data={"scenes": "Zora nad morzem | running on a wide sandy beach\n"
                        "Zora w lesie | sitting under a tall oak tree"},
    )
    html = wait_for_job(client, r.text)
    check("album się zbudował", "Nie udało się" not in html, html[:400])
    album_id = artifact_id(html)
    r = client.get(f"/artifacts/{album_id}/download")
    check("PDF się pobiera", r.status_code == 200, f"({r.status_code})")
    check("to naprawdę PDF", r.content[:4] == b"%PDF", r.content[:20])
    check("nazwa pliku z rozszerzeniem .pdf",
          ".pdf" in r.headers.get("content-disposition", ""),
          r.headers.get("content-disposition", ""))

    print("\n1c2. Brak faster-whisper to komunikat, nie ModuleNotFoundError")
    from core.providers.asr import komunikat_importu

    # Brak samej biblioteki: to konfiguracja, nie awaria - jest opcjonalna.
    m = komunikat_importu(ImportError("No module named 'faster_whisper'",
                                      name="faster_whisper"))
    check("brak biblioteki radzi ją zainstalować", "faster-whisper==1.1.0" in m, m)
    check("i podpowiada profil cloud", "cloud" in m, m)

    # Zależność, która zniknęła wyżej: faster-whisper 1.1.0 importuje `requests`,
    # ale go nie deklaruje - liczył na huggingface_hub, a ten w 1.x przesiadł
    # się na httpx. Rada "zainstaluj faster-whisper" wysyłałaby wtedy po coś,
    # co użytkownik już ma.
    m = komunikat_importu(ImportError("No module named 'requests'", name="requests"))
    check("brak zależności nazywa TĘ zależność", "'requests'" in m, m)
    check("i nie każe instalować faster-whisper", "faster-whisper==1.1.0" not in m, m)
    check("mówi, że sam faster-whisper JEST", "jest zainstalowany" in m, m)

    print("\n8a. Copywriter: formaty biorą się z FORMATS, nie z szablonu")
    from apps.copywriter.prompts import FORMATS

    f = client.get("/apps/copywriter").text
    for klucz, spec in FORMATS.items():
        # Lista w formularzu powstaje z FORMATS - dołożenie formatu to jeden
        # wpis w słowniku, bez dotykania manifestu ani HTML-a.
        check(f"format '{klucz}' jest w formularzu", f'value="{klucz}"' in f, klucz)
    check("jest e-mail", "email" in FORMATS)

    r = client.post("/apps/copywriter/run",
                    data={"source_text": "Ustalenia ze spotkania.", "format": "email",
                          "tone": "do klienta, formalnie"})
    html = wait_for_job(client, r.text)
    check("e-mail się generuje", "Nie udało się" not in html, html[:200])
    check("tytuł wyniku mówi, co to jest", "E-mail" in html, html[:300])

    print("\n8b. Tłumacz: sam rozpoznaje, czy dostał napisy, czy tekst")
    # Napisy równie często wkleja się do pola tekstowego, co wgrywa plikiem,
    # więc pytanie użytkownika "co to jest" byłoby pytaniem o coś, co widać.
    r = client.get("/apps/subtitles")
    check("apka nazywa się Tłumacz", "Tłumacz" in r.text)
    # Slug zostaje `subtitles`: po nim idą uprawnienia i stare wyniki.
    check("slug niezmieniony", r.status_code == 200)

    r = client.post("/apps/subtitles/run",
                    data={"srt": SRT_PRZYKLAD, "language": "English"})
    html = wait_for_job(client, r.text)
    napisy = artifact_id(html)
    r = client.get(f"/artifacts/{napisy}")
    check("napisy zostają napisami", "00:00:01,000" in r.text, r.text[:200])
    r = client.get(f"/artifacts/{napisy}/download")
    check("i pobierają się jako .srt",
          ".srt" in r.headers.get("content-disposition", ""),
          r.headers.get("content-disposition", ""))

    r = client.post("/apps/subtitles/run",
                    data={"srt": "Pierwszy akapit.\n\nDrugi akapit, bez czasów.",
                          "language": "German"})
    html = wait_for_job(client, r.text)
    tekst = artifact_id(html)
    r = client.get(f"/artifacts/{tekst}")
    check("zwykły tekst zostaje tekstem", "niemiecki" in r.text, r.text[:300])
    # Typ `text` daje przełącznik widoku i przekazanie dalej do copywritera.
    check("dostaje przełącznik widoku", "Tekst źródłowy" in r.text)
    r = client.get(f"/artifacts/{tekst}/download")
    check("i pobiera się jako .txt", ".txt" in r.headers.get("content-disposition", ""))

    from core.registry import apps_accepting
    check("tłumacz przyjmuje też transkrypt",
          "subtitles" in [a.slug for a in apps_accepting("transcript")])

    print("\n8c. Transkryptor pozwala nagrać zamiast wgrywać")
    # Nagranie ląduje w TYM SAMYM polu co plik z dysku, więc serwer o nagrywaniu
    # nic nie wie - nie było trzeba ani jednej nowej trasy.
    r = client.get("/apps/transcriber")
    check("jest panel nagrywania", "data-nagrywanie" in r.text)
    check("mikrofon i kamera do wyboru",
          'data-zrodlo="mikrofon"' in r.text and 'data-zrodlo="kamera"' in r.text)
    check("skrypt wczytany", "nagrywanie.js" in r.text)
    check("skrypt się serwuje", client.get("/static/nagrywanie.js").status_code == 200)
    # Apki bez `record` w manifeście nie mają powodu go pobierać.
    check("inne apki go nie pobierają",
          "nagrywanie.js" not in client.get("/apps/copywriter").text)

    print("\n9b. Kolorowanka: bohater tak samo w obu krokach")
    # Zgłoszone z użycia: w krok 1 bohatera podawać nie trzeba (jest domyślny),
    # a w kroku 2 zdjęcie było OBOWIĄZKOWE - choć mowa o tej samej postaci.
    for slug in ("color-scenes", "color-book"):
        f = client.get(f"/apps/{slug}").text
        check(f"{slug}: jest pole bohatera", 'name="hero"' in f)
        # `default` na polu tekstowym w ogóle nie działało: szablon czytał
        # tylko prefill, więc wartość domyślna żyła wyłącznie w kodzie apki.
        check(f"{slug}: wartość domyślna WIDAĆ w formularzu",
              'value="Zora, pies"' in f, f[f.find('name="hero"') - 60:][:160])

    r = client.post("/apps/color-book/run",
                    data={"scenes": "Zora na plaży | sitting on a beach",
                          "hero": "Zora, pies"})
    html = wait_for_job(client, r.text)
    check("album powstaje BEZ zdjęcia referencyjnego", "Kolorowanka" in html, html[:300])
    album = artifact_id(html)
    r = client.get(f"/artifacts/{album}")
    # Bez zdjęcia postać jest spójna tylko tyle, ile wynika z opisu - i wynik
    # ma to mówić wprost, a nie zostawiać człowieka z gorszym albumem bez powodu.
    check("wynik mówi, że zabrakło zdjęcia", "Bez zdjęcia referencyjnego" in r.text)

    # Bohater przenosi się między krokami sam - inaczej trzeba go przepisywać
    # z ekranu i łatwo o dwa różne opisy tej samej postaci.
    r = client.post("/apps/color-scenes/run",
                    data={"story": "Opowieść o psie.", "hero": "Burek, kundelek",
                          "count": "3"})
    sceny = artifact_id(wait_for_job(client, r.text))
    f = client.get(f"/apps/color-book?from_artifact={sceny}").text
    check("bohater ze scen wypełnia pole w albumie", 'value="Burek, kundelek"' in f)
    check("i bije wartość domyślną", 'value="Zora, pies"' not in f)

    print("\n9c. Widać, o co hub pyta model")
    # Zgłoszone z użycia: przy wyszukiwarce źródeł widać zapytania agenta,
    # przy kolorowance nie było widać nic poza paskiem postępu - a to właśnie
    # tam dopracowuje się prompt i chce się wiedzieć, o CO pyta, nie tylko że pyta.
    from core.models import Job

    def podglad(html: str) -> str:
        """Tekst, który apka wypuściła przez ctx.emit w trakcie zadania."""
        jid = re.search(r'hx-get="/jobs/([a-f0-9]+)"', html)
        if not jid:
            return ""
        with session_scope() as db:
            return db.get(Job, jid.group(1)).partial or ""

    r = client.post("/apps/color-scenes/run",
                    data={"story": "Pies na plaży.", "hero": "Zora, pies", "count": "3"})
    html = wait_for_job(client, r.text)
    p_sceny = podglad(r.text)
    check("sceny: widać instrukcję dla modelu", "Jesteś projektantem" in p_sceny,
          p_sceny[:120])
    check("sceny: widać pytanie", "--- pytanie ---" in p_sceny)
    check("sceny: widać odpowiedź", "--- odpowiedź ---" in p_sceny)

    sceny_id = artifact_id(html)
    r = client.get(f"/artifacts/{sceny_id}")
    check("sceny: instrukcja zostaje w szczegółach", "instrukcja" in r.text)
    # Wielolinijkowa wartość w komórce tabeli zlewa się w jedną linię.
    check("długie metadane w zwijanym bloku", "pokaż (" in r.text)

    # NAJWAŻNIEJSZE: treść scen jest chainowana do albumu i parsowana linia
    # po linii, więc dopisanie tam promptu zrobiłoby z niego fikcyjne sceny.
    f = client.get(f"/apps/color-book?from_artifact={sceny_id}").text
    w_polu = f.split('name="scenes"')[1].split("</textarea>")[0]
    check("prompt NIE trafia do pola scen albumu", "Jesteś projektantem" not in w_polu,
          w_polu[:120])
    check("w polu są same sceny", w_polu.count("|") >= 1 and "##" not in w_polu)

    r = client.post("/apps/color-book/run",
                    data={"scenes": "Zora na plaży | sitting on a beach",
                          "hero": "Zora, pies"})
    html = wait_for_job(client, r.text)
    p_album = podglad(r.text)
    check("album: widać prompt każdej strony", "coloring book page" in p_album,
          p_album[:150])
    check("album: widać, co się z nią stało", "-> gotowe," in p_album or "-> BŁĄD" in p_album)
    r = client.get(f"/artifacts/{artifact_id(html)}")
    # Okno postępu znika razem z zadaniem, a do promptów wraca się po godzinach.
    check("album: prompty zostają w wyniku", "Prompty wysłane do modelu" in r.text)

    print("\n10. Cudzego pliku nie da się pobrać")
    obcy = TestClient(app)
    obcy.post("/login", data={"email": "bogdan@inna.pl"}, follow_redirects=True)
    r = obcy.get(f"/artifacts/{album_id}/download")
    check("obcy dostaje 404, nie plik", r.status_code == 404, f"({r.status_code})")

    print("\n11. Plik spoza magazynu nie wychodzi na zewnątrz")
    # Gdyby apka zapisała do `path` cokolwiek spoza katalogu huba, trasa
    # pobierania i tak ma odmówić - sam filtr po użytkowniku by nie wystarczył.
    from core.models import Artifact

    with session_scope() as db:
        art = db.get(Artifact, album_id)
        art.path = "/etc/passwd"
        db.commit()
    r = client.get(f"/artifacts/{album_id}/download")
    check("ścieżka spoza FILES_DIR odrzucona", r.status_code == 404, f"({r.status_code})")

    print("\n12. Profil firmy: cytat jest SPRAWDZANY, nie przyjmowany na słowo")
    # Zmierzone na żywo: Bielik na stronie firmowej (15 tys. znaków) wypełnił
    # osiem pól na osiem i ZERO z ośmiu cytatów naprawdę występowało w tekście.
    # Bez sprawdzenia w kodzie reguła dowodowa jest ozdobą - człowiek widzi
    # cytat i przestaje sprawdzać.
    from apps.company_profile.app import _cytat_w_materiale, _bez_spacji, _material, _pasuje
    from apps.company_profile.app import _uporzadkuj
    from apps.company_profile.app import run as profil_run
    from apps.company_profile.schema import KOLEJNOSC, Pole, Profil

    MATERIAL = "Pierzemy tapicerkę metodą ekstrakcyjną.\nDojeżdżamy pod wskazany adres."
    bez = _bez_spacji(MATERIAL)
    check("prawdziwy fragment jest odnajdywany",
          _cytat_w_materiale("Pierzemy tapicerkę metodą ekstrakcyjną", bez))
    check("zmyślony fragment nie przechodzi",
          not _cytat_w_materiale("Nasza marka to synonim profesjonalizmu", bez))
    # Łamanie wierszy w markdownie rozjeżdża dosłowność bez winy modelu.
    check("łamanie wiersza nie psuje dopasowania",
          _cytat_w_materiale("ekstrakcyjną. Dojeżdżamy pod wskazany adres", bez))

    def _profil(**pola):
        pelne = {k: Pole() for k in KOLEJNOSC}
        pelne.update(pola)
        return Profil(**pelne)

    wynik = _uporzadkuj(_profil(
        co_sprzedaje=Pole(wartosc="pranie tapicerki",
                          skad="Pierzemy tapicerkę metodą ekstrakcyjną", pewnosc="wprost"),
        kto_klient=Pole(wartosc="taksówkarze",
                        skad="Naszymi klientami są firmy i instytucje", pewnosc="wprost"),
        jaki_problem=Pole(wartosc="brudne fotele", skad="", pewnosc="wprost"),
    ), MATERIAL)
    check("zawsze osiem pól, w ustalonej kolejności", tuple(wynik) == KOLEJNOSC)
    check("cytat odnaleziony w materiale zostaje ustaleniem",
          wynik["co_sprzedaje"]["pewnosc"] == "wprost", str(wynik["co_sprzedaje"]))
    # Wartość zostaje - bywa sensowna - ale przestaje udawać ustalenie.
    check("zmyślony cytat obniża pole do 'niepotwierdzone'",
          wynik["kto_klient"]["pewnosc"] == "niepotwierdzone"
          and wynik["kto_klient"]["wartosc"] == "taksówkarze", str(wynik["kto_klient"]))
    check("brak cytatu też nie daje ustalenia",
          wynik["jaki_problem"]["pewnosc"] == "niepotwierdzone")
    check("pole, o którym model zmilczał, jest puste",
          wynik["marka"]["pewnosc"] == "brak" and wynik["marka"]["wartosc"] == "")

    # Model potrafi oddać poprawny JSON o WŁASNYCH kluczach. Przy polach
    # opcjonalnych taki obiekt przechodził walidację i dawał pusty profil -
    # czyli awarię wyglądającą jak "firma nic o sobie nie mówi".
    try:
        Profil.model_validate({"Analiza tekstu": "cokolwiek"})
        check("wymyślony kształt odpowiedzi jest odrzucany", False, "(przeszedł)")
    except Exception as e:
        check("wymyślony kształt odpowiedzi jest odrzucany",
              str(e).count("Field required") == len(KOLEJNOSC), str(e)[:60])

    print("\n12b. Wzmianki z sieci: cudza firma odpada w kodzie")
    # Najgroźniejszy tryb awarii: profil innej firmy o podobnej nazwie,
    # wypełniony cytatami - fałsz w przebraniu dowodu.
    class _Traf:
        def __init__(self, title, url, content):
            self.title, self.url, self.content = title, url, content

    slowa = {"golden", "frame", "media"}
    check("trafienie z domeny firmy przechodzi",
          _pasuje(_Traf("cokolwiek", "https://goldenframe.example/o-nas", "tekst"),
                  slowa, "goldenframe.example"))
    check("trafienie z pełną nazwą przechodzi",
          _pasuje(_Traf("Golden Frame Media - opinie", "https://katalog.pl/x", "firma"),
                  slowa, ""))
    check("inna firma o podobnej nazwie odpada",
          not _pasuje(_Traf("Golden Frame - ramy do obrazów", "https://inna.pl", "ramy"),
                      slowa, ""))

    print("\n12c. Nieudane pobranie widać, ale nie zabija zadania")
    class _Padajacy:
        def pobierz(self, url):
            raise RuntimeError("Nie udało się pobrać strony (ściana logowania)")

    class _CtxZPadem:
        search = _Padajacy()

    material, przebieg = _material(_CtxZPadem(), "https://facebook.com/firma", "notatki z wizytówki")
    check("notatki ratują przebieg mimo padniętej strony", "notatki" in material)
    check("porażka pobierania jest wypisana",
          any("NIE UDAŁO SIĘ" in w for w in przebieg), str(przebieg))

    class _CtxBezNiczego:
        search = _Padajacy()
        def progress(self, *a, **k): pass
        def emit(self, *a, **k): pass

    try:
        profil_run(_CtxBezNiczego(), {"nazwa": "Firma", "www": "https://x.pl", "notatki": ""})
        check("brak materiału to czytelny błąd", False, "(nie rzuciło wyjątku)")
    except ValueError as e:
        check("brak materiału to czytelny błąd", "wklej notatki" in str(e), str(e)[:90])
    except Exception as e:
        check("brak materiału to czytelny błąd", False, f"{type(e).__name__}: {e}")

    print("\n12d. Haczyk w formularzu jest haczykiem")
    # Bez gałęzi w szablonie pole typu `checkbox` wychodziło jako input tekstowy,
    # czyli zawsze prawdziwy - a wyszukiwanie kosztuje kredyty.
    r = client.get("/apps/company-profile")
    check("formularz profilu się rysuje", r.status_code == 200, f"({r.status_code})")
    check("pole 'szukaj' to checkbox",
          'type="checkbox" id="szukaj"' in r.text, "(brak checkboxa)")
    check("haczyk jest domyślnie wyłączony",
          'id="szukaj"' in r.text and "checked" not in r.text.split('id="szukaj"')[1][:120])

    print("\n13. Odrzucony plik ma być WIDOCZNY, nie tylko odesłany")
    # Najdroższa usterka tego dnia: hub renderował poprawny komunikat „Plik jest
    # za duży", odsyłał go z kodem 413, a HTMX 1.9 podmienia WYŁĄCZNIE 2xx -
    # więc przeglądarka wyrzucała panel i kliknięcie „Uruchom" nie robiło nic.
    # Na telefonie po dwóch minutach wysyłania. Tak samo znikały: brak dostępu,
    # wyczerpany limit i brak wymaganego pliku.
    import core.artifacts as modul_artefaktow

    prawdziwy_limit = modul_artefaktow.MAX_UPLOAD_BYTES
    try:
        modul_artefaktow.MAX_UPLOAD_BYTES = 10       # 10 bajtów
        r = client.post(
            "/apps/transcriber/run",
            files={"file": ("dlugie.mp3", io.BytesIO(b"x" * 500), "audio/mpeg")},
        )
        check("za duży plik to odpowiedź, nie cisza", r.status_code == 413, f"({r.status_code})")
        check("odpowiedź NIESIE komunikat po polsku",
              "za duży" in r.text and "limit" in r.text.lower(), r.text[:120])
    finally:
        modul_artefaktow.MAX_UPLOAD_BYTES = prawdziwy_limit

    # Strona musi umieć ten panel wstawić - inaczej serwer mówi w próżnię.
    strona = client.get("/apps/transcriber").text
    check("HTMX dostaje instrukcję podmiany błędów 4xx",
          "htmx:beforeSwap" in strona and "shouldSwap" in strona,
          "(brak obsługi w base.html)")

    print("\n13b. Limit widać w formularzu, zanim cokolwiek poleci")
    check("przy polu na plik stoi limit w MB", "maksymalnie" in strona and "MB" in strona)
    check("przeglądarka zna limit do sprawdzenia", 'data-maks-mb="' in strona, "(brak atrybutu)")
    check("wysyłka jest wstrzymywana przed startem",
          "htmx:beforeRequest" in strona, "(brak bramki po stronie przeglądarki)")

    # `hidden` przegrywało z `display: inline-flex` na przycisku, więc
    # „Zatrzymaj" w panelu nagrywania świecił się zawsze.
    css = client.get("/static/style.css").text
    check("atrybut hidden wygrywa z regułą przycisku",
          "[hidden]" in css and "display: none !important" in css, "(brak reguły)")

    print("\n14. Niemy plik mówi, dlaczego jest niemy")
    # faster-whisper wywalał się w środku PyAV na "IndexError: tuple index out
    # of range" - wyjątek z pętli po strumieniach kontenera. Użytkownikowi nie
    # mówi on ABSOLUTNIE nic o tym, że wysłał nagranie ekranu bez dźwięku,
    # a to najczęstszy przypadek: systemowy rejestrator (także w GNOME)
    # domyślnie nagrywa bez audio.
    from core.providers.asr import _powod_braku_dzwieku, sprawdz_dzwiek

    powod = _powod_braku_dzwieku({"video"}) or ""
    check("sam obraz: mówi, że brakuje dźwięku", "NIE MA ścieżki dźwiękowej" in powod, powod[:60])
    check("sam obraz: podpowiada nagranie ekranu", "nagranie ekranu" in powod, powod[:80])
    check("dźwięk obecny: przepuszczamy", _powod_braku_dzwieku({"audio", "video"}) is None)
    check("sam dźwięk też przechodzi", _powod_braku_dzwieku({"audio"}) is None)
    pusty = _powod_braku_dzwieku(set()) or ""
    check("pusty kontener: sugeruje przerwaną wysyłkę", "przerwało" in pusty, pusty[:60])

    # Bez PyAV (obraz CPU) sprawdzenie ma MILCZEĆ, a nie blokować transkrypcję.
    import builtins

    prawdziwy_import = builtins.__import__

    def bez_av(name, *a, **k):
        if name == "av":
            raise ImportError("No module named 'av'")
        return prawdziwy_import(name, *a, **k)

    try:
        builtins.__import__ = bez_av
        check("brak PyAV nie blokuje transkrypcji", sprawdz_dzwiek("/cokolwiek.mp4") is None)
    finally:
        builtins.__import__ = prawdziwy_import

    print("\n15. Leaderboard: kontrakt, który skopiuje każda kolejna apka")
    # Runner jest skryptem, nie częścią `core` - bo `core` NIGDY nie importuje
    # apek, a pomiar z definicji musi sięgnąć do ich kodu.
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "lb_runner", pathlib.Path(__file__).resolve().parent.parent / "scripts" / "leaderboard.py"
    )
    lb = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(lb)

    zadania = lb.znajdz_zadania()
    check("runner znajduje zadanie profilu firmy", "company-profile" in zadania, str(list(zadania)))
    # Apka bez `benchmark.py` to normalna apka, nie błąd.
    check("apki bez pomiaru są pomijane", "transcriber" not in zadania, str(list(zadania)))

    zadanie = zadania["company-profile"]
    check("zadanie ma nazwę", bool(getattr(zadanie, "NAZWA", "")))
    check("zadanie wskazuje metrykę główną", getattr(zadanie, "GLOWNA", "") == "potwierdzone")
    check("zadanie ma materiał w repo", bool(getattr(zadanie, "MATERIALY", {})))
    check("przebieg jest funkcją", callable(getattr(zadanie, "przebieg", None)))

    # Metryki muszą pochodzić z kodu APKI, nie być liczone drugi raz -
    # inaczej leaderboard mierzy co innego, niż dostaje użytkownik.
    from core.providers import get_llm

    metryki = zadanie.przebieg(get_llm(), zadanie.MATERIALY["krotki-proza"])
    check("przebieg zwraca metrykę główną", "potwierdzone" in metryki, str(metryki))
    check("przebieg zwraca same liczby",
          all(isinstance(v, (int, float)) for v in metryki.values()), str(metryki))

    print("\n15b. Jeden przebieg to anegdota - podsumowanie mówi to wprost")
    # qwen2.5-coder dał kolejno 6, 3 i 3. Pierwszy przebieg wyglądał dwa razy
    # lepiej niż prawda, więc tabela musi pokazywać rozrzut, nie jedną liczbę.
    check("pojedynczy wynik bez rozrzutu", lb.podsumuj([4]) == "4", lb.podsumuj([4]))
    check("wiele wyników pokazuje medianę i rozrzut",
          lb.podsumuj([6, 3, 3]) == "3 (3–6)", lb.podsumuj([6, 3, 3]))
    check("brak wyników nie wywraca tabeli", lb.podsumuj([]) == "—")

    # Druga warstwa materiałów: prawdziwe strony firm NIE mają trafiać
    # do publicznego repo, a pomiar ma się dać powtórzyć u siebie.
    tymczasowy = pathlib.Path(os.environ["HUB_DATA_DIR"]) / "probny-lb"
    (tymczasowy / "leaderboard" / "materialy").mkdir(parents=True, exist_ok=True)
    (tymczasowy / "leaderboard" / "materialy" / "moja-strona.md").write_text(
        "treść lokalna", encoding="utf-8"
    )
    polaczone = lb.materialy_zadania(zadanie, tymczasowy)
    check("materiał z repo zostaje", "krotki-proza" in polaczone)
    check("materiał z DATA_DIR jest doklejany", polaczone.get("moja-strona") == "treść lokalna",
          str(list(polaczone)))

    print("\n15c. Panel leaderboardu: tylko admin, i bez wiedzy o apkach")
    # `core` NIGDY nie importuje apek, więc plik z wynikami musi opisywać
    # sam siebie - runner zapisuje przy każdym wierszu nazwę zadania i metryki.
    import json as _json

    from core.leaderboard import zadania as czytaj_zadania

    katalog = pathlib.Path(os.environ["HUB_DATA_DIR"]) / "lb-panel"
    katalog.mkdir(parents=True, exist_ok=True)
    (katalog / "przyklad.json").write_text(_json.dumps({"przebiegi": [
        {"kiedy": "2026-09-22T10:00:00", "zadanie": "przyklad", "nazwa": "Zadanie próbne",
         "glowna": "trafienia", "model": "slaby", "material": "krotki", "razy": 3,
         "bledy": 0, "sekundy": 5, "metryki": {"trafienia": [1, 1, 2]}},
        {"kiedy": "2026-09-22T10:00:00", "zadanie": "przyklad", "nazwa": "Zadanie próbne",
         "glowna": "trafienia", "model": "mocny", "material": "krotki", "razy": 3,
         "bledy": 0, "sekundy": 9, "metryki": {"trafienia": [7, 8, 8]}},
        {"kiedy": "2026-09-22T10:00:00", "zadanie": "przyklad", "nazwa": "Zadanie próbne",
         "glowna": "trafienia", "model": "padajacy", "material": "krotki", "razy": 3,
         "bledy": 3, "sekundy": 2, "metryki": {}},
        # starszy pomiar tej samej pary - ma przegrać z nowszym, a nie uśrednić się
        {"kiedy": "2026-09-01T10:00:00", "zadanie": "przyklad", "nazwa": "Zadanie próbne",
         "glowna": "trafienia", "model": "mocny", "material": "krotki", "razy": 3,
         "bledy": 0, "sekundy": 9, "metryki": {"trafienia": [0, 0, 0]}},
    ]}, ensure_ascii=False), encoding="utf-8")

    z = czytaj_zadania(katalog)
    check("panel czyta zadanie z pliku", len(z) == 1 and z[0].nazwa == "Zadanie próbne")
    check("metryka główna pochodzi z pliku, nie z importu apki", z[0].glowna == "trafienia")
    wyniki = z[0].materialy["krotki"]
    check("najlepszy model na górze", wyniki[0].model == "mocny", wyniki[0].model)
    check("mediana, nie pierwszy przebieg", wyniki[0].mediana == 8, str(wyniki[0].mediana))
    check("rozrzut widoczny", wyniki[0].rozrzut == "7–8", wyniki[0].rozrzut)
    # Uśrednienie starego pomiaru z nowym pokazywałoby liczbę, której nie było -
    # między pomiarami zmienia się prompt.
    check("starszy pomiar tej samej pary nie miesza się z nowszym",
          wyniki[0].przebiegi == 3, str(wyniki[0].przebiegi))
    padajacy = [w for w in wyniki if w.model == "padajacy"][0]
    # Zero znaczyłoby "zmierzone i słabe". Model, który nie skończył ani jednego
    # przebiegu, nie ma wyniku - i tabela musi to rozróżniać.
    check("model bez udanego przebiegu nie dostaje zera",
          padajacy.przebiegi == 0 and padajacy.bledy == 3, str(padajacy))

    # Leaderboard mówi, jakie modele stoją w tej instancji - klientowi do niczego.
    r = client.get("/admin/leaderboard")
    check("zwykły użytkownik nie widzi leaderboardu", r.status_code == 403, f"({r.status_code})")

    print("\n16. Proporcje obrazu ustawia APKA, nie tylko config.yaml")
    # Przez długi czas dało się je podać wyłącznie w konfiguracji, czyli raz
    # na profil. Jedna apka potrzebuje w jednym przebiegu kilku: panel komiksu
    # jest pionowy jak reel, plansza otwierająca bywa pozioma, a zestaw reklam
    # ma trzy formaty naraz.
    from PIL import Image as _Image

    from core.providers.images import AimlImages, DummyImages

    atrapa = DummyImages()
    ksztalty = {
        pr: _Image.open(io.BytesIO(atrapa.generate("x", aspect_ratio=pr))).size
        for pr in ("3:4", "9:16", "16:9", "1:1")
    }
    check("atrapa rysuje pionowo dla 9:16", ksztalty["9:16"][0] < ksztalty["9:16"][1])
    check("atrapa rysuje poziomo dla 16:9", ksztalty["16:9"][0] > ksztalty["16:9"][1])
    check("atrapa rysuje kwadrat dla 1:1", ksztalty["1:1"][0] == ksztalty["1:1"][1])
    # Atrapa rysująca zawsze 3:4 kłamałaby o układzie i demo wyglądałoby
    # inaczej niż produkcja - a po to jest.
    check("różne proporcje dają różne rozmiary", len(set(ksztalty.values())) == 4, str(ksztalty))
    check("bzdurne proporcje nie wywracają zadania",
          _Image.open(io.BytesIO(atrapa.generate("x", aspect_ratio="???"))).size == ksztalty["3:4"])

    # Prawdziwy provider ma wysłać to, o co poprosiła apka - nie to, co stoi
    # w config.yaml.
    wyslane = {}

    class _Odpowiedz:
        def raise_for_status(self): pass
        def json(self): return {"data": [{"b64_json": "AA=="}]}  # cokolwiek niepustego

    import core.providers.images as modul_obrazow

    prawdziwy_post = modul_obrazow.httpx.post
    try:
        def _szpieg(url, **kw):
            wyslane.update(kw.get("json") or {})
            return _Odpowiedz()

        modul_obrazow.httpx.post = _szpieg
        prov = AimlImages({"api_key_env": "OBRAZY_TEST", "aspect_ratio": "3:4"})
        prov.api_key = "udawany"
        prov.generate("kadr", aspect_ratio="9:16")
        check("provider wysyła proporcje z apki", wyslane.get("aspect_ratio") == "9:16",
              str(wyslane.get("aspect_ratio")))
        wyslane.clear()
        prov.generate("kadr")
        check("bez wskazania zostaje wartość z config.yaml",
              wyslane.get("aspect_ratio") == "3:4", str(wyslane.get("aspect_ratio")))
    finally:
        modul_obrazow.httpx.post = prawdziwy_post

    print("\n17. Scenarzysta komiksu: kod decyduje, model pisze")
    from apps.comics_script.app import MAKS_DOPYTAN, POLA, _nastepne_pole, _wczytaj_profil
    from apps.comics_script.app import finish as cs_finish
    from apps.comics_script.app import start as cs_start
    from apps.comics_script.app import step as cs_step
    from core.context import notebook_context

    ctx = notebook_context()
    PELNY = "\n".join(f"{k}: wartość {k}" for k in POLA)

    # Format profilu jest ten sam, który wypisuje `company_profile` - i dlatego
    # jego wynik wstawia się tu bez przepisywania.
    wczytane = _wczytaj_profil(PELNY + "\nnotatka: coś mojego")
    check("profil firmy wczytuje się wprost", all(wczytane[k]["ok"] for k in POLA))
    check("obca linia jest ignorowana, nie wywraca wczytania", "notatka" not in wczytane)

    w = cs_start(ctx, {"profil": PELNY, "rola": "właścicielem", "odcinkow": "4"})
    check("komplet w profilu pomija wywiad", w["state"]["faza"] == "bohater", w["state"]["faza"])
    check("agent proponuje kandydatów", "bohater" in w["message"].lower())

    # Najważniejsza gwarancja tej apki: wywiad musi się SKOŃCZYĆ, nawet gdy
    # rozmówca nie odpowiada na nic. "Pytaj, aż będzie komplet" to przepis
    # na przesłuchanie bez końca.
    w = cs_start(ctx, {"profil": "co_sprzedaje: pranie tapicerki", "rola": "właścicielem"})
    check("niepełny profil uruchamia wywiad", w["state"]["faza"] == "wywiad")
    for i in range(len(POLA) * MAKS_DOPYTAN + 2):
        if w["state"]["faza"] != "wywiad":
            break
        w = cs_step(ctx, w["state"], "nie wiem")
    check("wywiad kończy się mimo braku odpowiedzi",
          w["state"]["faza"] == "bohater", f"(utknął na {w['state']['faza']}, tura {i})")
    check("żadne pole nie było dopytywane więcej niż dwa razy",
          all(v["dopytania"] <= MAKS_DOPYTAN for v in w["state"]["pola"].values()),
          str({k: v["dopytania"] for k, v in w["state"]["pola"].items()}))
    check("wybór następnego pola należy do kodu", _nastepne_pole(
        {k: {"wartosc": "", "ok": True, "dopytania": 0} for k in POLA}) is None)

    # Bohater wybrany własnymi słowami, nie numerem - to też musi przejść.
    w = cs_step(ctx, w["state"], "Rysiek, taksówkarz z nocnej zmiany")
    check("własny bohater przyjęty", "Rysiek" in w["state"]["bohater"]["imie"])
    check("po bohaterze idzie formuła serii", w["state"]["faza"] == "seria")

    w = cs_step(ctx, w["state"], "ok")
    check("akceptacja serii zaczyna pisanie odcinków", w["state"]["faza"] == "odcinki")
    w = cs_step(ctx, w["state"], "ok")
    check("zaakceptowany odcinek trafia do napisanych", len(w["state"]["napisane"]) == 1)

    art = cs_finish(ctx, w["state"])
    check("wynik jest odcinkiem do przekazania dalej", art["type"] == "comic-episode")
    check("treść ma nagłówek odcinka", "## Odcinek 1" in art["content"], art["content"][:60])
    # Treść idzie do reżysera i jest parsowana linia po linii - bohater
    # i formuła nie mają prawa się tam znaleźć.
    check("bohater i formuła siedzą w metadanych, nie w treści",
          "Rysiek" in art["meta"]["bohater"] and "Rysiek" not in art["content"])

    # Seria należy do OSOBY: pamięć zapisana pod jej identyfikatorem.
    from core.pamiec import Katalog

    moja = Katalog("komiks", uzytkownik=ctx.user.id)
    check("zaakceptowana seria zostaje w pamięci osoby", bool(moja.dopisane()), str(moja.dopisane()))

    print("\n18. Reżyser: prompty to osobny artefakt, dialogi nie idą do modelu")
    from apps.comics_director.app import parsuj_sceny
    from apps.comics_director.app import run as rezyser

    sceny = parsuj_sceny("## Odcinek 1\n1. Rysiek zagląda do bagażnika | RYSIEK: No nie dziś.\n"
                         "2. Zbliżenie na fotel\n\n")
    check("nagłówek odcinka jest pomijany", len(sceny) == 2, str(sceny))
    check("linia bez kreski to scena bez dialogu", sceny[1] == ("Zbliżenie na fotel", ""))

    sb = rezyser(ctx, {"odcinek": "1. A | X: raz\n2. B\n3. C",
                       "bohater": "Rysiek, taksówkarz", "styl": "kreskówkowy"})
    check("storyboard to osobny typ artefaktu", sb["type"] == "comic-prompts")
    check("kadrów tyle, co scen — model bywa skąpy", sb["meta"]["kadrow"] == 3,
          str(sb["meta"]["kadrow"]))
    check("każdy kadr ma proporcje i miejsce na dymek",
          all("[dymek:" in l and "[" in l for l in sb["content"].splitlines()), sb["content"][:80])
    # Dialog w prompcie skończyłby się napisem w kadrze, napisanym z błędem.
    check("dialog NIE trafia do promptu", "X: raz" not in sb["content"], sb["content"][:100])
    check("dialog czeka w metadanych dla kroku trzeciego", "X: raz" in sb["meta"]["dialogi"])

    try:
        rezyser(ctx, {"odcinek": "1. A", "bohater": "", "styl": "manga"})
        check("brak bohatera to czytelny błąd", False, "(nie rzuciło)")
    except ValueError as e:
        check("brak bohatera to czytelny błąd", "bohater" in str(e).lower(), str(e)[:60])

    print("\n19. Rysowanie komiksu: dymki rysuje program, nie model")
    import zipfile as _zip

    from apps.comics_maker.app import parsuj_dialogi, parsuj_storyboard
    from apps.comics_maker.app import run as rysuj

    kadry = parsuj_storyboard("1. [16:9][dymek: dół] wide shot, no text\n2. bez nawiasów")
    check("nawiasy czytane poprawnie", kadry[0]["proporcje"] == "16:9" and kadry[0]["dymek"] == "dół")
    # Człowiek poprawia ten tekst ręcznie i ma prawo dopisać linię bez ozdobników.
    check("linia bez nawiasów dostaje wartości domyślne",
          kadry[1]["proporcje"] == "9:16" and kadry[1]["dymek"] == "góra", str(kadry[1]))
    check("'(brak)' nie jest dialogiem", parsuj_dialogi("1. (brak)\n2. A: tak") == {2: "A: tak"})

    w = rysuj(ctx, {"prompty": "1. [9:16][dymek: góra] a, no text\n2. [9:16][dymek: dół] b, no text",
                    "dialogi": "1. RYSIEK: No nie dziś.", "marka": "Auto-Spa"})
    check("wynik to paczka z klatkami", w["type"] == "comic-pages" and w["path"].endswith(".zip"))
    with _zip.ZipFile(w["path"]) as z:
        w_paczce = z.namelist()
    check("w paczce są PNG-i dla montażu", sum(1 for n in w_paczce if n.endswith(".png")) == 3,
          str(w_paczce))
    check("i PDF do przeglądu", "odcinek.pdf" in w_paczce, str(w_paczce))
    check("dymek tylko tam, gdzie jest dialog", w["meta"]["dymkow"] == 1, str(w["meta"]))
    # Marka pojawia się TYLKO na planszy końcowej - w kadrach jej nie ma.
    check("plansza końcowa doklejona", w["meta"]["kadrow"] == 3, str(w["meta"]["kadrow"]))

    bez_marki = rysuj(ctx, {"prompty": "1. [9:16][dymek: góra] a, no text", "dialogi": ""})
    check("bez marki nie ma planszy końcowej", bez_marki["meta"]["kadrow"] == 1)

    # Jeden odrzucony kadr nie może zabrać pozostałych, które już kosztowały.
    class _Kapryśny:
        name = "kapryśny"
        def __init__(self): self.ile = 0
        def generate(self, prompt, *, reference=None, **kw):
            self.ile += 1
            if self.ile == 1:
                raise RuntimeError("Model odrzucił kadr.")
            return ctx.images.generate(prompt, reference=reference, **kw)

    class _CtxKapryśny:
        user, artifacts, images = ctx.user, ctx.artifacts, _Kapryśny()
        def progress(self, *a, **k): pass
        def emit(self, *a, **k): pass

    czesciowy = rysuj(_CtxKapryśny(), {
        "prompty": "1. [9:16][dymek: góra] a, no text\n2. [9:16][dymek: góra] b, no text",
        "dialogi": "", "marka": ""})
    check("jeden nieudany kadr nie zabiera reszty",
          czesciowy["meta"]["kadrow"] == 1 and czesciowy["meta"]["nieudanych"] == 1,
          str(czesciowy["meta"]))
    check("nieudany kadr jest wypisany w wyniku", "BŁĄD" in czesciowy["content"])

    print("\n20. Profil firmy to wspólny słownik, nie kopia w każdej apce")
    # W `core` wyłącznie dlatego, że czytają go TRZY apki: profil pisze,
    # scenarzysta i koncepty reklam czytają. Przy jednej zostałby u niej.
    from core.profil_firmy import POLA as POLA_WSPOLNE
    from core.profil_firmy import opis as opis_profilu
    from core.profil_firmy import wczytaj as wczytaj_profil

    prof = wczytaj_profil("co_sprzedaje: pranie\nnotatka: moja\njaki_problem: plamy")
    check("wczytuje znane pola", prof["co_sprzedaje"] == "pranie" and prof["jaki_problem"] == "plamy")
    check("obca linia nie trafia do słownika", "notatka" not in prof)
    check("brakujące pola są puste, nie znikają", set(prof) == set(POLA_WSPOLNE))
    # Model poinformowany, że czegoś nie wiemy, zaczyna to zgadywać.
    check("puste pola nie idą do promptu", "marka" not in opis_profilu(prof))

    print("\n21. Koncepty reklam: brief dla maszyny, nie tekst dla człowieka")
    from apps.ad_concepts.app import run as koncepty

    k = koncepty(ctx, {"profil": "co_sprzedaje: pranie tapicerki\nczego_nie_wolno: bez cudów",
                       "odbiorca": "kierowcy", "ton": "rzeczowy", "wariantow": "3"})
    check("koncepty to osobny typ artefaktu", k["type"] == "ad-concepts")
    check("każdy wariant ma cztery pola rozdzielone kreską",
          all(len(l.split("|")) == 4 for l in k["content"].splitlines() if l.strip()),
          k["content"][:80])
    # `czego_nie_wolno` ma jechać dalej: to ono decyduje, czego reklama nie obieca.
    check("ograniczenia firmy zostają w metadanych", "bez cudów" in k["meta"]["czego_nie_wolno"])

    # Ten sam tekst obsługuje dwa wejścia - rozróżniamy je PO TREŚCI.
    wolny = koncepty(ctx, {"profil": "Sprzedajemy ręcznie robione świece sojowe.",
                           "ton": "ciepły", "wariantow": "3"})
    check("zwykły opis produktu też przechodzi", wolny["type"] == "ad-concepts")

    try:
        koncepty(ctx, {"profil": "  "})
        check("pusty profil to czytelny błąd", False, "(nie rzuciło)")
    except ValueError as e:
        check("pusty profil to czytelny błąd", "profil" in str(e).lower(), str(e)[:60])

    print("\n22. Kreacje: zdjęcie produktu jest WYMAGANE")
    import zipfile as _zip2

    from apps.product_ads.app import parsuj_warianty
    from apps.product_ads.app import run as kreacje

    w2 = parsuj_warianty("Nagłówek | tekst | CTA | brief\nSam nagłówek\n# komentarz")
    check("komplet pól czytany poprawnie", w2[0]["cta"] == "CTA" and w2[0]["wizual"] == "brief")
    # Ten tekst poprawia się ręcznie, a człowiek gubi kreski.
    check("brak kresek nie wywraca zadania",
          len(w2) == 2 and w2[1]["wizual"] == "Sam nagłówek", str(w2))

    # Kolorowanka bez zdjęcia rysuje bohatera z opisu i jest prawidłowa.
    # Reklama bez zdjęcia rysuje CUDZY produkt - wynik bezużyteczny, nie gorszy.
    try:
        kreacje(ctx, {"koncepty": "A | b | C | d", "zdjecie": ""})
        check("brak zdjęcia produktu zatrzymuje zadanie", False, "(nie rzuciło)")
    except ValueError as e:
        check("brak zdjęcia produktu zatrzymuje zadanie", "zdjęcie" in str(e).lower(), str(e)[:70])

    _b = io.BytesIO()
    _Image.new("RGB", (300, 300), "gray").save(_b, format="PNG")
    zdjecie = ctx.artifacts.store_bytes(".png", _b.getvalue())

    wyn = kreacje(ctx, {"koncepty": "Cisza | Trzy tryby | Zobacz | calm bedroom, no text",
                        "zdjecie": zdjecie, "formaty": "1:1 kwadrat,9:16 story"})
    check("każdy format to osobna kreacja", wyn["meta"]["kreacji"] == 2, str(wyn["meta"]))
    with _zip2.ZipFile(wyn["path"]) as z:
        nazwy = z.namelist()
    # Zmiana nagłówka ma być ponownym złożeniem warstw, a nie generowaniem tła.
    check("w paczce są też tła BEZ napisów",
          sum(1 for n in nazwy if n.startswith("bez-napisow/")) == 2, str(nazwy))
    check("i gotowe kreacje", sum(1 for n in nazwy if not n.startswith("bez-napisow/")) == 2)

    print("\n23. Poprawka zmienia TYLKO to, o co poproszono")
    # Pierwsza wersja przekazywała modelowi samą uwagę, bez poprzedniej wersji -
    # więc nie miał z czego zachować reszty i pisał wszystko na nowo. Zgłoszone
    # z prawdziwej rozmowy: prośba o zmianę punktu 1 dawała cztery nowe punkty,
    # a prośba o poprawę zdania w scenie 4 przepisywała cały odcinek.
    from apps.comics_script.app import _popraw_odcinek, _popraw_serie, _zgoda
    from apps.comics_script.app import step as cs_step2
    from apps.comics_script.schema import PoprawkaOdcinka, PoprawkaSerii

    SCENY = ("1. Kuchnia, pusta puszka kawy | ANNA: Znowu nie ma kawy...\n"
             "2. Anna przy telefonie, aplikacja z listą |\n"
             "3. Paczkomat, Anna wpisuje kod | ANNA: Idealnie na czas!\n"
             "4. Kuchnia, parująca filiżanka |")
    stan_odc = {"faza": "odcinki", "napisane": [], "tytuly": ["A", "B"],
                "formula": "F", "pola": {k: {"wartosc": "x", "ok": True} for k in POLA},
                "bohater": {"imie": "Anna", "opis": "mama trójki"}, "ile_odcinkow": 2,
                "szkic": {"tytul": "Kawa", "linie": SCENY}}

    w = _popraw_odcinek(ctx, dict(stan_odc), "w scenie 3 zamień kwestię na: Samo przyszło")
    linie_po = w["state"]["szkic"]["linie"].splitlines()
    linie_przed = SCENY.splitlines()
    nietkniete = [i for i in range(4) if linie_po[i] == linie_przed[i]]
    # Atrapa wskazuje jedną scenę; wszystkie pozostałe muszą zostać bajt w bajt.
    check("poprawka nie przepisuje całego odcinka", len(nietkniete) >= 3,
          f"(nietkniętych {len(nietkniete)} z 4)")
    check("numeracja scen zostaje ciągła",
          all(l.startswith(f"{i + 1}.") for i, l in enumerate(linie_po)), str(linie_po))
    check("liczba scen się nie zmienia", len(linie_po) == 4, str(len(linie_po)))

    # Pusta łatka to brak zrozumienia, nie zgoda - milczące pokazanie tej samej
    # wersji wyglądałoby jak zignorowanie prośby.
    class _PustaLatka:
        name = "pusta"
        def structured(self, prompt, *, schema, system=None, **kw):
            return schema()

    class _CtxPusty:
        user, artifacts, llm = ctx.user, ctx.artifacts, _PustaLatka()
        def progress(self, *a, **k): pass
        def emit(self, *a, **k): pass

    w2 = _popraw_odcinek(_CtxPusty(), dict(stan_odc), "zrób coś")
    check("niezrozumiała poprawka mówi to wprost", "Nie zrozumiałem" in w2["message"])
    check("przy niezrozumianej poprawce odcinek zostaje nietknięty",
          w2["state"]["szkic"]["linie"] == SCENY)

    stan_serii = {"faza": "seria", "napisane": [], "formula": "Stara formuła",
                  "tytuly": ["Mleko i chleb", "Kawa", "Warzywa", "Kolacja"],
                  "pola": {k: {"wartosc": "x", "ok": True} for k in POLA},
                  "bohater": {"imie": "Anna", "opis": "x"}, "ile_odcinkow": 4}
    w3 = _popraw_serie(ctx, dict(stan_serii), "punkt 1 zamień na: Dlaczego warto zamawiać kawę")
    zostaly = [t for t in ("Kawa", "Warzywa", "Kolacja") if t in w3["state"]["tytuly"]]
    check("przy zmianie jednego punktu pozostałe zostają", len(zostaly) == 3, str(w3["state"]["tytuly"]))
    check("wiadomość mówi, co zostało zmienione", "Zmieniłem" in w3["message"])

    print("\n23b. Zgoda to zgoda, a zdanie to poprawka")
    check("„ok” przechodzi jako zgoda", _zgoda("ok") and _zgoda("Ok.") and _zgoda("pasuje"))
    # To zdanie wcześniej przechodziło jako akceptacja albo - gorzej - zostawało
    # bohaterem.
    check("„pasuje mi, tylko zmień drugi” to poprawka", not _zgoda("pasuje mi, tylko zmień drugi"))

    stan_boh = {"faza": "bohater", "napisane": [], "ile_odcinkow": 4,
                "pola": {k: {"wartosc": "x", "ok": True} for k in POLA},
                "kandydaci": [{"imie": "Anna", "opis": "a", "dlaczego": ""},
                              {"imie": "Piotr", "opis": "b", "dlaczego": ""},
                              {"imie": "Kasia", "opis": "c", "dlaczego": ""}]}
    w4 = cs_step2(ctx, dict(stan_boh), "pasują mi bohaterzy")
    check("zgoda bez numeru pyta o numer, a nie zostaje bohaterem",
          w4["state"].get("bohater") is None and "numer" in w4["message"].lower(),
          str(w4["state"].get("bohater")))
    w5 = cs_step2(ctx, dict(stan_boh), "wybieram 2")
    check("numer w środku zdania jest rozpoznawany",
          w5["state"]["bohater"]["imie"] == "Piotr", str(w5["state"].get("bohater")))
    w6 = cs_step2(ctx, dict(stan_boh), "Rysiek, taksówkarz z nocnej zmiany, wiecznie zmęczony")
    check("własny opis bohatera nadal przechodzi", w6["state"]["bohater"]["imie"] == "Rysiek",
          str(w6["state"]["bohater"]["imie"]))

    print("\n" + "-" * 48)
    print(f"Zaliczone: {ok}   Błędy: {fail}\n")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
