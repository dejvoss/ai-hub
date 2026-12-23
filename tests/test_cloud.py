"""Profil `cloud` end-to-end. Uruchom: python tests/test_cloud.py

test_auth sprawdza samą weryfikację tożsamości, ale robi to na profilu `demo`.
Tutaj chodzi o to, czym profil produkcyjny RÓŻNI się od roboczego: brak wyboru
modelu, martwe logowanie deweloperskie, inne providery i odmowa startu przy
konfiguracji, która cicho otwierałaby huba.

Cloudflare Access udajemy własnym kluczem RSA - podmieniamy tylko pobieranie
klucza publicznego, cała reszta ścieżki weryfikacji zostaje prawdziwa.
"""
from __future__ import annotations

import os
import re
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

os.environ["HUB_SKIP_ENV_FILE"] = "1"
os.environ["HUB_PROFILE"] = "cloud"
os.environ["HUB_DATA_DIR"] = tempfile.mkdtemp(prefix="hub-cloud-")
# Celowo WŁĄCZONE: w profilu produkcyjnym i tak ma być martwe, bo działa Access.
os.environ["HUB_DEV_LOGIN"] = "1"
os.environ["HUB_TRUST_EMAIL_HEADER"] = "0"
os.environ["HUB_CF_TEAM_DOMAIN"] = "mojzespol.cloudflareaccess.com"
os.environ["HUB_CF_AUD"] = "prawidlowy-audience-tej-aplikacji"
os.environ["HUB_ADMIN_EMAILS"] = "admin@example.com"
os.environ["HUB_DEFAULT_QUOTA"] = "3"

import jwt  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import rsa  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

ISSUER = "https://mojzespol.cloudflareaccess.com"
AUD = "prawidlowy-audience-tej-aplikacji"
cf_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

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


def token(email: str = "klient@firma.pl") -> str:
    now = int(time.time())
    return jwt.encode(
        {"email": email, "aud": AUD, "iss": ISSUER,
         "iat": now - 10, "exp": now + 3600, "sub": "user-1"},
        cf_key, algorithm="RS256",
    )


def patch_verifier() -> None:
    import core.auth as auth

    verifier = auth.get_verifier()
    assert verifier is not None, "na profilu cloud weryfikator musi być włączony"

    class FakeKey:
        key = cf_key.public_key()

    class FakeJWKClient:
        def get_signing_key_from_jwt(self, _token):
            return FakeKey()

    verifier._jwk_client = FakeJWKClient()


def main() -> int:
    from core.config import ConfigError, Settings, get_settings
    from core.auth import get_or_create_user
    from core.db import session_scope
    from core.models import Job
    from core.quota import grant
    from core.registry import load_apps
    from main import app

    patch_verifier()
    s = get_settings()
    naglowki = {"Cf-Access-Jwt-Assertion": token()}
    admin = {"Cf-Access-Jwt-Assertion": token("admin@example.com")}
    c = TestClient(app)

    print("\n1. Profil wybiera providerów chmurowych")
    check("LLM to openai", s.llm_name == "openai", s.llm_name)
    check("transkrypcja przez Groqa", s.asr_name == "groq_asr", s.asr_name)
    check("obrazy przez AI/ML API", s.images_name == "aiml_images", s.images_name)
    check("wyszukiwanie przez Tavily", s.search_name == "tavily", s.search_name)

    # Linia startowa w logu: wymienia WSZYSTKIE cztery rodzaje providerów.
    # Wcześniej pokazywała dwa, więc dołożenie wyszukiwarki cicho z niej wypadło
    # i przy diagnozie wyglądało, jakby jej w ogóle nie było.
    from core.providers import opis_providerow

    opis = opis_providerow()
    for etykieta in ("LLM", "ASR", "obrazy", "wyszukiwanie"):
        check(f"log startowy wymienia: {etykieta}", etykieta in opis, opis)
    # Ta suita nie czyta .env, więc żaden klucz nie jest ustawiony - i właśnie
    # to ma być widać od razu przy starcie, a nie dopiero gdy ktoś czeka na wynik.
    check("brakujący klucz widać w logu startowym", "BRAK TAVILY_API_KEY" in opis, opis)

    print("\n1b. Transkrypcja przez API oddaje segmenty, nie sam tekst")
    # Bez `response_format: verbose_json` odpowiedź to goły tekst. Zadanie
    # kończyło się wtedy sukcesem, a przełącznik "napisy .srt" oddawał PUSTY
    # plik - błąd nie do zauważenia inaczej niż otwarciem wyniku.
    import httpx

    from core.providers import asr as modul_asr
    from core.srt import from_segments

    groq = modul_asr.GroqASR({})
    check("Groq ma własny adres", "api.groq.com" in groq.base_url, groq.base_url)
    check("Groq czyta GROQ_API_KEY", groq.api_key_env == "GROQ_API_KEY", groq.api_key_env)
    check("model wielojęzyczny domyślnie", "whisper-large-v3" in groq.model, groq.model)
    # Nazwa trafia do metadanych artefaktu - "openai_asr" przy Groqu byłoby
    # nieprawdą zapisaną w bazie.
    check("nazwa providera zgadza się z prawdą", groq.name == "groq_asr", groq.name)

    wyslane = {}

    class OdpowiedzUdawana:
        @staticmethod
        def raise_for_status():
            return None

        @staticmethod
        def json():
            return {
                "text": "Pierwsze zdanie. Drugie zdanie.",
                "language": "pl",
                "segments": [
                    {"start": 0.0, "end": 2.5, "text": "Pierwsze zdanie."},
                    {"start": 2.5, "end": 5.0, "text": "Drugie zdanie."},
                ],
            }

    def udawany_post(url, **kw):
        wyslane["url"] = url
        wyslane["data"] = kw.get("data", {})
        return OdpowiedzUdawana()

    prawdziwy_post = httpx.post
    modul_asr.httpx.post = udawany_post
    os.environ["GROQ_API_KEY"] = "klucz-testowy"
    try:
        groq = modul_asr.GroqASR({})
        wynik = groq.transcribe(__file__, language="pl")
    finally:
        modul_asr.httpx.post = prawdziwy_post
        os.environ.pop("GROQ_API_KEY", None)

    check("pyta o format z segmentami",
          wyslane["data"].get("response_format") == "verbose_json", str(wyslane["data"]))
    check("trafia na endpoint Groqa",
          wyslane["url"].endswith("/audio/transcriptions"), wyslane["url"])
    check("segmenty dojechały do apki", len(wynik.segments) == 2, str(wynik.segments))
    check("język wykryty przez model", wynik.language == "pl", str(wynik.language))
    srt = from_segments(wynik.segments)
    check("da się z tego złożyć napisy", "00:00:00,000 --> 00:00:02,500" in srt, srt[:120])

    print("\n2. Użytkownik biznesowy nie wybiera modelu, administrator tak")
    check("katalog modeli wyłączony dla zwykłego użytkownika",
          s.allow_model_choice is False)
    check("ale nie dla administratora", s.allow_model_choice_for(True) is True)

    # Klient: żadna apka nie pokazuje mu wyboru modelu.
    klient = {"Cf-Access-Jwt-Assertion": token("modele@firma.pl")}
    with session_scope() as db:
        kl = get_or_create_user(db, "modele@firma.pl")
        for slug in load_apps():
            grant(db, kl, slug, 3)
    for slug in load_apps():
        r = c.get(f"/apps/{slug}", headers=klient)
        if r.status_code != 200:
            continue
        check(f"klient: formularz '{slug}' bez pola modelu", 'id="_model"' not in r.text)

    # Administrator: widzi wybór, bo musi móc sprawdzić, czy słabszy wynik
    # to wina promptu, czy modelu - bez przestawiania profilu dla wszystkich.
    z_wyborem = 0
    for slug in load_apps():
        r = c.get(f"/apps/{slug}", headers=admin)
        if r.status_code == 200 and 'id="_model"' in r.text:
            z_wyborem += 1
    check("administrator widzi wybór modelu", z_wyborem > 0, f"({z_wyborem} apek)")

    # Brak pola w HTML-u nikomu nie przeszkadza dopisać go do żądania -
    # reguła musi obowiązywać także przy uruchomieniu, nie tylko przy widoku.
    r = c.post("/apps/researcher/run", headers=klient,
               data={"topic": "test", "where": "web", "_model": "gpt-4o"})
    m2 = re.search(r'hx-get="/jobs/([a-f0-9]+)"', r.text)
    if m2:
        with session_scope() as db:
            zapisany = db.get(Job, m2.group(1)).inputs
        check("model podrzucony przez klienta jest ignorowany",
              "gpt-4o" not in str(zapisany), str(zapisany))

    print("\n3. Logowanie deweloperskie jest martwe mimo HUB_DEV_LOGIN=1")
    # To jest ta pomyłka, która najciszej otwiera huba: ktoś zostawia zmienną
    # z maszyny deweloperskiej w produkcyjnym .env.
    r = c.get("/login")
    check("formularz niedostępny", r.status_code == 401, f"({r.status_code})")
    r = c.post("/login", data={"email": "kto@kolwiek.pl"}, follow_redirects=False)
    check("logowanie odrzucone", r.status_code == 403, f"({r.status_code})")

    print("\n4. Bez tokenu nie ma dostępu")
    # Strona główna jest publiczną witryną TAKŻE na profilu cloud - to jest
    # zamierzone, bo katalog narzędzi ma być widoczny przed rejestracją.
    # Sondą uwierzytelniania musi więc być trasa, która konta wymaga.
    r = c.get("/artifacts", follow_redirects=False)
    check("anonim odrzucony", r.status_code in (401, 302, 403), f"({r.status_code})")
    r = c.get("/artifacts", headers={"Cf-Access-Authenticated-User-Email": "admin@example.com"})
    check("sam nagłówek z e-mailem nie wystarcza", r.status_code != 200, f"({r.status_code})")
    # Witryna nie może wynosić niczego poza nazwami narzędzi: ani historii,
    # ani panelu, ani linków do infrastruktury instancji.
    r = c.get("/")
    check("witryna sama w sobie nie wymaga konta", r.status_code == 200, f"({r.status_code})")
    check("witryna nie pokazuje panelu admina", "/admin" not in r.text)
    # Na profilu z Access `/login` jest MARTWE (oddaje 401), więc przycisk
    # logowania na witrynie nie ma prawa tam prowadzić - inaczej obcy klika
    # „Zaloguj się" i trafia w ślepą uliczkę. Kieruje pod ścieżkę chronioną,
    # a ekran logowania pokazuje Cloudflare.
    check("przycisk logowania nie prowadzi na martwe /login",
          'href="/login">Zaloguj' not in r.text, "(prowadzi na /login)")
    check("prowadzi pod ścieżkę chronioną przez Access",
          'href="/artifacts">Zaloguj' in r.text, "(nie znalazłem przycisku)")
    r = c.get("/", headers=naglowki)
    check("prawidłowy token wpuszcza", r.status_code == 200, f"({r.status_code})")
    check("rozpoznany właściwy user", "klient@firma.pl" in r.text)

    print("\n5. Dostęp nadaje administrator, nie samo zalogowanie")
    # W profilu demo trasa /login rozdaje limity na wszystkie apki. Przez
    # Cloudflare Access nikt tej trasy nie dotyka, więc nowy klient ma pusto -
    # i to jest zamierzone: w produkcji dostęp nadaje się świadomie.
    r = c.get("/", headers=naglowki)
    check("nowy klient nie ma żadnej apki", "Nie masz jeszcze dostępu" in r.text, r.text[:300])
    check("wie, co zrobić i jaki ma adres", "klient@firma.pl" in r.text)
    # Formularz świadomie oddaje 200 z wyjaśnieniem zamiast gołego 403 -
    # ale przycisk jest zablokowany, a uruchomienie odrzucone po stronie serwera.
    r = c.get("/apps/yt-seo", headers=naglowki)
    check("formularz tłumaczy brak dostępu", "disabled" in r.text, r.text[:200])
    r = c.post("/apps/yt-seo/run", headers=naglowki, data={"transcript": "cokolwiek"})
    check("uruchomienie odrzucone mimo wysłania wprost", r.status_code == 403,
          f"({r.status_code})")

    print("\n6. Ścieżka nadania dostępu przez panel admina")
    r = c.post("/admin/grant", headers=admin, follow_redirects=False,
               data={"email": "klient@firma.pl", "app_slug": "yt-seo", "quota": "3"})
    check("admin nadaje dostęp", r.status_code in (200, 302), f"({r.status_code})")
    r = c.get("/", headers=naglowki)
    check("klient widzi teraz narzędzie", "YouTube SEO" in r.text, r.text[:300])
    check("widać stan limitu", "3 z 3 pozostało" in r.text, r.text[:400])

    print("\n7. Brak klucza API to komunikat, nie traceback")
    # Na tym profilu apki liczą przez API. Bez klucza mają powiedzieć, czego
    # brakuje - użytkownik biznesowy nie ma się domyślać z logów.
    r = c.post("/apps/color-book/run", headers=admin,
               data={"scenes": "Test | sitting on a bench"},
               files={"reference": ("x.png", b"\x89PNG\r\n\x1a\n", "image/png")})
    m = re.search(r'hx-get="/jobs/([a-f0-9]+)"', r.text)
    if m:
        for _ in range(40):
            h = c.get(f"/jobs/{m.group(1)}", headers=admin)
            if 'data-job="w-toku"' not in h.text:
                break
            time.sleep(0.25)
        check("mówi o brakującym kluczu", "Brak klucza API" in h.text, h.text[:200])
        check("nie pokazuje nazwy wyjątku", "RuntimeError" not in h.text)
        check("próba wróciła na licznik", "Próba została zwrócona" in h.text)

    print("\n8. Konfiguracja, która cicho otwierałaby huba, nie wstaje")
    def zbuduj(**env):
        stare = {k: os.environ.get(k) for k in env}
        os.environ.update({k: v for k, v in env.items()})
        try:
            Settings({"profile": "cloud", "profiles": {"cloud": {}}}).validate()
            return None
        except ConfigError as e:
            return str(e)
        finally:
            for k, v in stare.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v

    blad = zbuduj(HUB_CF_AUD="")
    check("połowiczny Access = odmowa startu", blad is not None and "AUD" in blad, str(blad))
    blad = zbuduj(HUB_CF_TEAM_DOMAIN="", HUB_CF_AUD="", HUB_DEV_LOGIN="0")
    check("brak jakiegokolwiek uwierzytelnienia = odmowa startu",
          blad is not None and "uwierzytelniania" in blad, str(blad))

    # Najcichsza pomyłka wdrożeniowa: .env przeniesione z maszyny deweloperskiej,
    # Access jeszcze nie powstał. Hub wstawał, tunel go wystawiał, a formularz
    # "wpisz dowolny e-mail" wisiał w internecie razem z panelem admina.
    blad = zbuduj(HUB_CF_TEAM_DOMAIN="", HUB_CF_AUD="", HUB_DEV_LOGIN="1")
    check("profil cloud z samym logowaniem dev = odmowa startu",
          blad is not None and "logowaniem deweloperskim" in blad, str(blad))
    check("komunikat mówi, co zrobić",
          blad is not None and "HUB_CF_TEAM_DOMAIN" in blad and "demo" in blad, str(blad))

    # Te same ustawienia w profilu roboczym mają być w porządku - inaczej
    # zablokowalibyśmy normalną pracę u siebie.
    stare = os.environ.get("HUB_PROFILE")
    os.environ["HUB_PROFILE"] = "local"
    try:
        Settings({"profile": "local", "profiles": {"local": {}}}).validate()
        check("ten sam zestaw w profilu 'local' przechodzi", True)
    except ConfigError as e:
        check("ten sam zestaw w profilu 'local' przechodzi", False, str(e))
    finally:
        os.environ["HUB_PROFILE"] = stare or "cloud"

    print("\n" + "-" * 48)
    print(f"Zaliczone: {ok}   Błędy: {fail}\n")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
