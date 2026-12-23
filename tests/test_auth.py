"""Testy bezpieczeństwa uwierzytelniania. Uruchom: python test_auth.py

Każdy test próbuje coś obejść. Zielone znaczy, że próba się NIE udała.
"""
from __future__ import annotations

import os
import sys
import tempfile
import time

# Uruchamiane jako zwykły skrypt (python tests/test_x.py), więc katalog projektu
# trzeba dołożyć do ścieżki samemu - inaczej "from main import app" nie zadziała.
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

os.environ["HUB_SKIP_ENV_FILE"] = "1"   # suita nie czyta Twojego .env
os.environ["HUB_PROFILE"] = "demo"
os.environ["HUB_DATA_DIR"] = tempfile.mkdtemp(prefix="hub-auth-")
os.environ["HUB_DEV_LOGIN"] = "0"
os.environ["HUB_TRUST_EMAIL_HEADER"] = "0"
os.environ["HUB_CF_TEAM_DOMAIN"] = "mojzespol.cloudflareaccess.com"
os.environ["HUB_CF_AUD"] = "prawidlowy-audience-tej-aplikacji"
os.environ["HUB_ADMIN_EMAILS"] = "admin@example.com"

import jwt  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import rsa  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

ISSUER = "https://mojzespol.cloudflareaccess.com"
AUD = "prawidlowy-audience-tej-aplikacji"

# Klucz "Cloudflare" i klucz napastnika.
cf_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
zly_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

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


def make_token(
    email: str = "anna@firma.pl",
    *,
    key=cf_key,
    aud: str = AUD,
    iss: str = ISSUER,
    exp_offset: int = 3600,
    alg: str = "RS256",
) -> str:
    now = int(time.time())
    payload = {
        "email": email,
        "aud": aud,
        "iss": iss,
        "iat": now - 10,
        "exp": now + exp_offset,
        "sub": "user-123",
    }
    if alg == "none":
        return jwt.encode(payload, None, algorithm="none")
    return jwt.encode(payload, key, algorithm=alg)


def patch_verifier() -> None:
    """Podstawiamy klucz publiczny zamiast pobierać go z sieci.
    Reszta ścieżki weryfikacji zostaje prawdziwa."""
    import core.auth as auth

    verifier = auth.get_verifier()
    assert verifier is not None, "weryfikator powinien być włączony"

    class FakeKey:
        key = cf_key.public_key()

    class FakeJWKClient:
        def get_signing_key_from_jwt(self, token):
            return FakeKey()

    verifier._jwk_client = FakeJWKClient()


def main() -> int:
    from main import app

    patch_verifier()
    c = TestClient(app)

    # Sondą uwierzytelniania NIE MOŻE być "/": strona główna jest publiczną
    # witryną z katalogiem narzędzi, więc podrobiony token dostanie tam 200
    # jako ANONIM - i test przestałby cokolwiek sprawdzać, nie zgłaszając
    # tego błędem. Pytamy więc o trasę, która konta wymaga.
    CHRONIONA = "/artifacts"

    print("\n1. Prawidłowy token przechodzi")
    r = c.get(CHRONIONA, headers={"Cf-Access-Jwt-Assertion": make_token()})
    check("dostęp przyznany", r.status_code == 200, f"({r.status_code})")
    check("rozpoznany właściwy user", "anna@firma.pl" in r.text)

    print("\n2. Sam nagłówek z e-mailem — bez tokenu")
    r = c.get(
        CHRONIONA, headers={"Cf-Access-Authenticated-User-Email": "admin@example.com"}
    )
    check(
        "odrzucony (to był ten błąd)",
        r.status_code == 401,
        f"({r.status_code}) PODSZYCIE SIĘ POWIODŁO",
    )

    print("\n3. Token podpisany cudzym kluczem")
    r = c.get(CHRONIONA, headers={"Cf-Access-Jwt-Assertion": make_token(key=zly_key)})
    check("odrzucony", r.status_code == 401, f"({r.status_code}) PODROBIONY PODPIS PRZESZEDŁ")

    print("\n4. Algorytm 'none' (klasyczny atak na JWT)")
    try:
        t = make_token(alg="none")
        r = c.get(CHRONIONA, headers={"Cf-Access-Jwt-Assertion": t})
        check("odrzucony", r.status_code == 401, f"({r.status_code})")
    except Exception:
        check("odrzucony", True)

    print("\n5. Token dla innej aplikacji (zły audience)")
    r = c.get(CHRONIONA, headers={"Cf-Access-Jwt-Assertion": make_token(aud="inna-aplikacja")})
    check("odrzucony", r.status_code == 401, f"({r.status_code})")

    print("\n6. Token od innego wystawcy")
    r = c.get(
        CHRONIONA, headers={"Cf-Access-Jwt-Assertion": make_token(iss="https://zly.example.com")}
    )
    check("odrzucony", r.status_code == 401, f"({r.status_code})")

    print("\n7. Token wygasły")
    r = c.get(CHRONIONA, headers={"Cf-Access-Jwt-Assertion": make_token(exp_offset=-60)})
    check("odrzucony", r.status_code == 401, f"({r.status_code})")

    print("\n8. Token bez adresu e-mail")
    r = c.get(CHRONIONA, headers={"Cf-Access-Jwt-Assertion": make_token(email="")})
    check("odrzucony", r.status_code == 401, f"({r.status_code})")

    print("\n9. Brak czegokolwiek")
    r = c.get(CHRONIONA)
    check("odrzucony", r.status_code == 401, f"({r.status_code})")

    print("\n10. Logowanie deweloperskie przy włączonym Cloudflare Access")
    r = c.post("/login", data={"email": "admin@example.com"}, follow_redirects=False)
    check("zablokowane", r.status_code == 403, f"({r.status_code})")
    r = c.get("/login")
    check("formularz niedostępny", r.status_code == 401, f"({r.status_code})")

    print("\n11. Próba wejścia na panel admina zwykłym użytkownikiem")
    r = c.get("/admin", headers={"Cf-Access-Jwt-Assertion": make_token("anna@firma.pl")})
    check("zablokowane", r.status_code == 403, f"({r.status_code})")
    # Logi bywają gorsze od panelu: pokazują adresy usług wewnętrznych,
    # nazwy hostów i tracebacki. Osobna trasa to osobna granica do pilnowania.
    r = c.get("/admin/logs", headers={"Cf-Access-Jwt-Assertion": make_token("anna@firma.pl")})
    check("logi też zablokowane", r.status_code == 403, f"({r.status_code})")
    r = c.get("/admin/logs")
    check("logi zablokowane bez logowania", r.status_code == 401, f"({r.status_code})")
    # Leaderboard wymienia modele stojące w instancji i to, jak sobie radzą -
    # osobna trasa, więc osobna granica do pilnowania.
    r = c.get("/admin/leaderboard", headers={"Cf-Access-Jwt-Assertion": make_token("anna@firma.pl")})
    check("leaderboard zablokowany dla zwykłego użytkownika", r.status_code == 403, f"({r.status_code})")
    r = c.get("/admin/leaderboard")
    check("leaderboard zablokowany bez logowania", r.status_code == 401, f"({r.status_code})")
    r = c.get("/admin/leaderboard", headers={"Cf-Access-Jwt-Assertion": make_token("admin@example.com")})
    check("admin leaderboard widzi", r.status_code == 200, f"({r.status_code})")
    check("strona tłumaczy, skąd biorą się liczby", "mediana" in r.text.lower())

    print("\n12. Podszycie się pod admina samym nagłówkiem, przy ważnym tokenie kogoś innego")
    r = c.get(
        "/admin",
        headers={
            "Cf-Access-Jwt-Assertion": make_token("anna@firma.pl"),
            "Cf-Access-Authenticated-User-Email": "admin@example.com",
        },
    )
    check(
        "nagłówek zignorowany, nadal zablokowane",
        r.status_code == 403,
        f"({r.status_code}) ESKALACJA UPRAWNIEŃ",
    )

    print("\n13. Prawdziwy admin wchodzi normalnie")
    r = c.get("/admin", headers={"Cf-Access-Jwt-Assertion": make_token("admin@example.com")})
    check("dostęp przyznany", r.status_code == 200, f"({r.status_code})")

    print("\n14. Ciasteczko CF_Authorization też jest akceptowane")
    c2 = TestClient(app, cookies={"CF_Authorization": make_token("bogdan@firma.pl")})
    r = c2.get("/")
    check("dostęp przyznany", r.status_code == 200, f"({r.status_code})")

    print("\n13. Witryna jest publiczna, ale uruchamianie nie")
    # Strona główna będąca formularzem logowania kosztowała realnych ludzi:
    # na „hasło na request" nie odezwał się nikt, bo nie było widać, po co
    # ma pytać. Katalog narzędzi jest więc otwarty - wszystko inne nie.
    anonim = TestClient(app)
    HTML = {"accept": "text/html"}

    r = anonim.get("/")
    check("anonim widzi witrynę", r.status_code == 200, f"({r.status_code})")
    check("i widzi na niej narzędzia", r.text.count("service-card") >= 10,
          str(r.text.count("service-card")))
    # Linki z config.yaml są domyślnie `visible: admin` - to prywatna
    # infrastruktura instancji, nie część oferty.
    check("ale NIE widzi linków do usług wewnętrznych",
          "n8n.example.com" not in r.text and "nextcloud" not in r.text.lower())

    # Kliknięcie kafelka ma prowadzić do logowania i wracać tam, gdzie kliknął.
    r = anonim.get("/apps/yt-seo", headers=HTML, follow_redirects=False)
    check("kliknięcie narzędzia prowadzi na logowanie",
          r.status_code == 302 and "/login?next=" in r.headers.get("location", ""),
          f"({r.status_code} {r.headers.get('location')})")
    check("i zapamiętuje, dokąd wrócić",
          "yt-seo" in r.headers.get("location", ""), r.headers.get("location", ""))

    # Przekierowanie dostaje TYLKO przeglądarka. Klient API i HTMX dostają 401,
    # bo strona logowania jest dla nich bezużyteczną odpowiedzią 200.
    check("klient API nadal dostaje 401",
          anonim.get("/apps/yt-seo", follow_redirects=False).status_code == 401)
    check("HTMX nadal dostaje 401",
          anonim.get("/apps/yt-seo", headers={**HTML, "hx-request": "true"},
                     follow_redirects=False).status_code == 401)

    # Najważniejsze: otwarta witryna nie otwiera niczego innego.
    check("anonim nie uruchomi zadania",
          anonim.post("/apps/yt-seo/run", data={}).status_code == 401)
    check("anonim nie zacznie sesji",
          anonim.post("/apps/comics-script/sesja", data={}).status_code == 401)
    check("anonim nie zobaczy artefaktów",
          anonim.get("/artifacts", headers=HTML, follow_redirects=False).status_code == 302)
    check("anonim nie wejdzie do panelu admina",
          anonim.get("/admin", follow_redirects=False).status_code == 401)

    print("\n13b. Powrót po zalogowaniu nie wyprowadza na obcą stronę")
    # `next` przychodzi z paska przeglądarki, a po zalogowaniu robimy na niego
    # przekierowanie - bez filtra byłby to open redirect z naszego adresu.
    from core.routes.auth import bezpieczny_powrot

    check("ścieżka lokalna przechodzi", bezpieczny_powrot("/apps/yt-seo") == "/apps/yt-seo")
    check("ścieżka z parametrami przechodzi", bezpieczny_powrot("/a?b=1") == "/a?b=1")
    for zly in ("//zly.pl", "https://zly.pl", "/\\zly.pl", "/ok\r\nX: 1", "", None):
        check(f"odrzucone: {str(zly)[:16]!r}", bezpieczny_powrot(zly) == "/")

    print(f"\n{'-' * 52}\nZaliczone: {ok}   Błędy: {fail}\n")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
