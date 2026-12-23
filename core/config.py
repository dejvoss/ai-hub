"""Konfiguracja huba.

Jedno miejsce, w którym rozstrzyga się "lokalnie czy w chmurze".
Apki nigdy nie czytają tego pliku bezpośrednio - dostają gotowy kontekst.
"""
from __future__ import annotations

import logging
import os
import secrets
from functools import lru_cache
from pathlib import Path

import yaml

log = logging.getLogger(__name__)


class ConfigError(RuntimeError):
    """Konfiguracja, przy której hub nie ma prawa wstać."""


# Profil, który wystawiamy na świat. Obowiązują go ostrzejsze reguły niż
# profili roboczych - patrz Settings.validate().
PRODUCTION_PROFILE = "cloud"

BASE_DIR = Path(__file__).resolve().parent.parent


def load_env_file(path: Path | None = None) -> int:
    """Wczytuje .env do środowiska procesu. Zwraca liczbę ustawionych zmiennych.

    W kontenerze robi to compose (`env_file:`), ale poza kontenerem - przez
    ./start.sh, gołe `uvicorn`, notatnik w Jupyterze - nie robił tego NIKT.
    Plik .env leżał wtedy nieprzeczytany: klucze API nie działały, a hub
    odmawiał startu, bo nie widział HUB_DEV_LOGIN.

    Zmienna już obecna w środowisku ma pierwszeństwo - dokładnie jak w Dockerze,
    gdzie `docker run -e` bije zawartość env_file. Dzięki temu wczytanie pliku
    niczego nie psuje tam, gdzie środowisko jest już ustawione.
    """
    # Testy ustawiają to, żeby suita nie zależała od tego, co akurat masz
    # w swoim .env - inaczej jedna zmiana lokalnej konfiguracji potrafiłaby
    # wywrócić testy na Twojej maszynie i tylko na niej.
    if os.getenv("HUB_SKIP_ENV_FILE") == "1":
        return 0
    path = path or BASE_DIR / ".env"
    if not path.exists():
        return 0
    ustawione = 0
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value
            ustawione += 1
    return ustawione


def _podejrzyj(path: Path, klucz: str) -> str | None:
    """Czyta jedną wartość z pliku, NIC nie ustawiając w środowisku.

    Potrzebne, bo o tym, który plik wczytać, decyduje HUB_PROFILE - a ten
    często siedzi właśnie w pliku.
    """
    if not path.exists():
        return None
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line.startswith(f"{klucz}="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    return None


def _profil_z_config() -> str | None:
    path = Path(os.getenv("HUB_CONFIG", BASE_DIR / "config.yaml"))
    if not path.exists():
        return None
    try:
        return (yaml.safe_load(path.read_text(encoding="utf-8")) or {}).get("profile")
    except Exception:
        return None


def load_env(base: Path | None = None) -> list[str]:
    """Wczytuje .env.<profil>, potem wspólny .env. Zwraca nazwy wczytanych plików.

    Trzy warstwy, od najsilniejszej:

      1. środowisko procesu (powłoka, `docker run -e`, `environment:` w compose),
      2. `.env.<profil>` - to, co różni maszynę roboczą od serwera,
      3. `.env` - wspólne: klucze API, adresy administratorów, limity.

    Profil bierzemy ze środowiska albo z `.env`. Bez niego czytamy sam `.env` -
    plik profilowy jest dodatkiem, nie warunkiem działania.
    """
    base = base or BASE_DIR
    if os.getenv("HUB_SKIP_ENV_FILE") == "1":
        return []

    wspolny = base / ".env"
    # Ostatnia deska: profil zapisany w config.yaml. Bez tego profil, na którym
    # hub FAKTYCZNIE działa, mógłby być inny niż plik .env.<profil>, który się
    # wczytał - a to jest różnica nie do wyśledzenia z zewnątrz.
    profil = (os.getenv("HUB_PROFILE")
              or _podejrzyj(wspolny, "HUB_PROFILE")
              or _profil_z_config())

    wczytane = []
    # Pierwszy zapis wygrywa, więc plik profilu MUSI iść przed wspólnym.
    for sciezka in ([base / f".env.{profil}"] if profil else []) + [wspolny]:
        if sciezka.exists():
            load_env_file(sciezka)
            wczytane.append(sciezka.name)
    return wczytane


load_env()

DATA_DIR = Path(os.getenv("HUB_DATA_DIR", BASE_DIR / "data"))
FILES_DIR = DATA_DIR / "files"


class Settings:
    def __init__(self, raw: dict):
        self.raw = raw
        # env ma pierwszeństwo nad plikiem - dzięki temu ten sam obraz
        # dockerowy działa lokalnie i w chmurze bez przebudowy
        self.profile: str = os.getenv("HUB_PROFILE", raw.get("profile", "local"))
        self.profiles: dict = raw.get("profiles", {})
        self.providers: dict = raw.get("providers", {})
        self.default_quota: int = int(
            os.getenv("HUB_DEFAULT_QUOTA", raw.get("default_quota", 5))
        )
        self.database_url: str = os.getenv(
            "HUB_DATABASE_URL", f"sqlite:///{DATA_DIR / 'hub.db'}"
        )
        # Bez ustawionego klucza losujemy nowy przy każdym starcie: sesje nie
        # przeżyją restartu, ale nikt nie podrobi ciasteczka znaną wartością.
        env_secret = os.getenv("HUB_SECRET_KEY", "").strip()
        self.secret_key: str = env_secret or secrets.token_urlsafe(32)
        self.secret_key_is_ephemeral: bool = not env_secret

        # Tryb dev: formularz logowania samym mailem, bez hasła.
        # DOMYŚLNIE WYŁĄCZONY - włączasz go świadomie, na swojej maszynie.
        self.dev_login: bool = os.getenv("HUB_DEV_LOGIN", "0") == "1"
        self.admin_emails: set[str] = {
            e.strip().lower()
            for e in os.getenv("HUB_ADMIN_EMAILS", "").split(",")
            if e.strip()
        }

        # --- uwierzytelnianie przez Cloudflare Access -----------------------
        # Podanie obu wartości włącza weryfikację podpisu JWT.
        # AUD skopiujesz z konfiguracji aplikacji w panelu Cloudflare Zero Trust.
        self.cf_team_domain: str = os.getenv("HUB_CF_TEAM_DOMAIN", "").strip()
        self.cf_aud: str = os.getenv("HUB_CF_AUD", "").strip()

        # --- uwierzytelnianie przez OIDC (Pocket ID lub cokolwiek, co gada OIDC) ---
        # Pozostałe URL-e (authorization, token, jwks, end_session, userinfo)
        # bierzemy z {issuer}/.well-known/openid-configuration - jedno źródło
        # prawdy po stronie IdP, nie kopia w .env, która potrafi się rozjechać.
        self.oidc_issuer: str = os.getenv("HUB_OIDC_ISSUER", "").strip().rstrip("/")
        self.oidc_client_id: str = os.getenv("HUB_OIDC_CLIENT_ID", "").strip()
        self.oidc_client_secret: str = os.getenv("HUB_OIDC_CLIENT_SECRET", "").strip()
        self.oidc_redirect_uri: str = os.getenv("HUB_OIDC_REDIRECT_URI", "").strip()
        # Osobny klucz od HUB_SECRET_KEY: HS256-podpis ciasteczka sesji OIDC,
        # żeby rotacja kluczy sesji nie wywalała też CSRF-y SessionMiddleware.
        # Pusty = niedozwolone przy włączonym OIDC (sprawdza validate()).
        self.session_secret: str = os.getenv("HUB_SESSION_SECRET", "").strip()

        # Awaryjna furtka: ufaj samemu nagłówkowi z e-mailem, bez podpisu.
        # NIEBEZPIECZNE, jeśli do kontenera można dosięgnąć z pominięciem tunelu.
        # Domyślnie wyłączone i tak ma zostać.
        self.trust_email_header: bool = os.getenv("HUB_TRUST_EMAIL_HEADER", "0") == "1"

    @property
    def cf_enabled(self) -> bool:
        return bool(self.cf_team_domain and self.cf_aud)

    @property
    def oidc_enabled(self) -> bool:
        return bool(
            self.oidc_issuer
            and self.oidc_client_id
            and self.oidc_client_secret
            and self.oidc_redirect_uri
            and self.session_secret
        )

    def validate(self) -> None:
        """Odmawia startu przy konfiguracji, która cicho otwiera huba.

        Najgroźniejszy przypadek to literówka: ustawiasz HUB_CF_TEAM_DOMAIN,
        mylisz nazwę HUB_CF_AUD - i zamiast weryfikacji JWT dostajesz formularz
        "wpisz dowolny e-mail", wyglądający zupełnie normalnie. Połowiczna
        konfiguracja któregokolwiek trybu jest więc błędem, nie ostrzeżeniem.
        """
        half_cf = bool(self.cf_team_domain) != bool(self.cf_aud)
        if half_cf:
            brakuje = "HUB_CF_AUD" if self.cf_team_domain else "HUB_CF_TEAM_DOMAIN"
            raise ConfigError(
                f"Cloudflare Access skonfigurowany połowicznie - brakuje {brakuje}. "
                "Podaj obie wartości albo żadnej. Inaczej hub wpuszczałby "
                "każdego przez logowanie deweloperskie."
            )

        # OIDC: pięć zmiennych albo żadna. Tak samo jak CF, bo połowiczny OIDC
        # kończy się w najgorszym wariancie formularzem dev-login w internecie.
        oidc_pola = {
            "HUB_OIDC_ISSUER": self.oidc_issuer,
            "HUB_OIDC_CLIENT_ID": self.oidc_client_id,
            "HUB_OIDC_CLIENT_SECRET": self.oidc_client_secret,
            "HUB_OIDC_REDIRECT_URI": self.oidc_redirect_uri,
            "HUB_SESSION_SECRET": self.session_secret,
        }
        ustawione_oidc = [k for k, v in oidc_pola.items() if v]
        if ustawione_oidc and not self.oidc_enabled:
            brakuje = [k for k, v in oidc_pola.items() if not v]
            raise ConfigError(
                "OIDC skonfigurowany połowicznie - brakuje: "
                f"{', '.join(brakuje)}. "
                "Podaj wszystkie pięć zmiennych albo żadną. Inaczej hub "
                "startowałby z nieczynnym logowaniem OIDC i formularzem "
                "deweloperskim w jego miejsce."
            )

        if not (self.cf_enabled or self.oidc_enabled or self.dev_login or self.trust_email_header):
            raise ConfigError(
                "Żaden tryb uwierzytelniania nie jest aktywny - nikt się nie zaloguje. "
                "Ustaw HUB_OIDC_* (OIDC, np. Pocket ID), HUB_CF_TEAM_DOMAIN + HUB_CF_AUD "
                "(Cloudflare Access) albo HUB_DEV_LOGIN=1 (lokalnie)."
            )

        # Najcichsza z możliwych pomyłek przy wdrożeniu: HUB_DEV_LOGIN=1 zostaje
        # w .env przeniesionym z maszyny deweloperskiej, a strażnik (CF Access
        # albo OIDC) nie zdążył powstać. Hub wstaje, tunel go wystawia
        # i formularz „wpisz dowolny e-mail" wisi w internecie, z panelem
        # admina włącznie. Samo ostrzeżenie w logu na to nie wystarcza, bo
        # logów produkcyjnych nikt nie czyta w dniu wdrożenia.
        if (self.profile == PRODUCTION_PROFILE
                and self.dev_login
                and not (self.cf_enabled or self.oidc_enabled)):
            raise ConfigError(
                f"Profil '{PRODUCTION_PROFILE}' z samym logowaniem deweloperskim - "
                "każdy wpisałby dowolny e-mail i wszedł. Włącz Cloudflare Access "
                "(HUB_CF_TEAM_DOMAIN + HUB_CF_AUD) albo OIDC (HUB_OIDC_*), "
                "albo wyłącz HUB_DEV_LOGIN. Do lokalnych prób służą profile "
                "'demo' i 'local'."
            )

        if self.secret_key_is_ephemeral:
            log.warning(
                "HUB_SECRET_KEY nie jest ustawiony - wylosowano klucz na czas życia "
                "procesu. Sesje wygasną przy restarcie. Ustaw go na produkcji."
            )

    @property
    def llm_name(self) -> str:
        return self.profiles.get(self.profile, {}).get("llm", "openai")

    @property
    def asr_name(self) -> str:
        return self.profiles.get(self.profile, {}).get("asr", "openai_asr")

    @property
    def images_name(self) -> str:
        # Modelu obrazowego nie ma w wersji lokalnej, więc profil `local`
        # sięga po to samo API co chmura. Atrapę ma tylko demo.
        return self.profiles.get(self.profile, {}).get("images", "dummy_images")

    @property
    def search_name(self) -> str:
        # Wyszukiwarki nie da się postawić lokalnie, więc profil roboczy
        # sięga po to samo API co chmura. Atrapę ma tylko demo.
        return self.profiles.get(self.profile, {}).get("search", "dummy_search")

    def provider_for(self, kind: str) -> str:
        """Nazwa providera obsługującego dany rodzaj pracy: llm / asr / images.

        Apka deklaruje w MANIFEST `uses`, a hub sam wie, z którego katalogu
        pokazać modele. Bez tego transkryptor dostawał listę modeli Ollamy -
        czyli LLM-ów, których Whisper nigdy nie uruchomi.
        """
        return {
            "llm": self.llm_name,
            "asr": self.asr_name,
            "images": self.images_name,
            "search": self.search_name,
        }.get(kind, "")

    def provider_config(self, name: str) -> dict:
        return dict(self.providers.get(name, {}))

    # --- katalog modeli -----------------------------------------------------

    @property
    def allow_model_choice(self) -> bool:
        """Czy wybór modelu widzi ZWYKŁY użytkownik.

        Profil roboczy - tak: porównywanie modeli jest wtedy sensem pracy.
        Profil produkcyjny - nie: użytkownik biznesowy nie ma powodu wiedzieć,
        co to gpt-4o-mini, a każdy dodatkowy wybór to okazja do pomyłki.
        """
        return self._model_choice() is True

    def _model_choice(self):
        """Surowa wartość: True, False albo "admin"."""
        wartosc = self.profiles.get(self.profile, {}).get("allow_model_choice", False)
        return "admin" if str(wartosc).strip().lower() == "admin" else bool(wartosc)

    def allow_model_choice_for(self, is_admin: bool) -> bool:
        """Czy TEN użytkownik ma zobaczyć wybór modelu.

        Trzecia wartość `admin` istnieje, bo na produkcji obie skrajności są
        złe: klient nie ma powodu wybierać modelu, ale utrzymujący instancję
        musi móc sprawdzić, czy słabszy wynik to wina promptu, czy modelu.
        Bez tego jedyną drogą było przestawienie profilu dla wszystkich naraz.

        Ta sama trójka co przy linkach w config.yaml (`visible: admin`) -
        i celowo to samo słowo, żeby nie trzeba było zgadywać.
        """
        wybor = self._model_choice()
        return wybor is True or (wybor == "admin" and is_admin)

    def models_for(self, provider: str | None = None) -> list[dict]:
        """Lista modeli do wyboru dla providera, z etykietami i cenami."""
        cfg = self.providers.get(provider or self.llm_name, {})
        out = []
        for m in cfg.get("models") or []:
            if isinstance(m, str):
                m = {"id": m}
            out.append({
                "id": m["id"],
                "label": m.get("label", m["id"]),
                "price_in": m.get("price_in"),
                "price_out": m.get("price_out"),
            })
        return out

    def default_model(self, provider: str | None = None) -> str:
        return self.providers.get(provider or self.llm_name, {}).get("model", "")

    def model_allowed(self, model_id: str, provider: str | None = None) -> bool:
        """Model spoza katalogu odrzucamy - pole formularza to dane od użytkownika."""
        return any(m["id"] == model_id for m in self.models_for(provider))


@lru_cache
def get_settings() -> Settings:
    path = Path(os.getenv("HUB_CONFIG", BASE_DIR / "config.yaml"))
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) if path.exists() else {}
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    FILES_DIR.mkdir(parents=True, exist_ok=True)
    settings = Settings(raw or {})
    settings.validate()
    return settings
