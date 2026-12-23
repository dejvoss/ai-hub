"""Testy uwierzytelniania OIDC (Pocket ID albo cokolwiek, co mówi OIDC-iem).

Każdy test próbuje coś obejść. Zielone znaczy, że próba się NIE udała.

Atrapa IdP: klucz RSA generowany w setUp, ID token podpisujemy nim lokalnie,
token endpoint odpowiada przez monkey-patch na httpx.post. Discovery i JWKS
siedzą w cache instancji - nic nie leci na sieć.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

os.environ["HUB_SKIP_ENV_FILE"] = "1"
os.environ["HUB_PROFILE"] = "demo"
os.environ["HUB_DATA_DIR"] = tempfile.mkdtemp(prefix="hub-oidc-")
os.environ["HUB_DEV_LOGIN"] = "0"
os.environ["HUB_TRUST_EMAIL_HEADER"] = "0"
# CF osobno sprawdzany; tu minimalny zestaw OIDC
os.environ["HUB_CF_TEAM_DOMAIN"] = ""
os.environ["HUB_CF_AUD"] = ""
os.environ["HUB_OIDC_ISSUER"] = "https://test.idp"
os.environ["HUB_OIDC_CLIENT_ID"] = "ai-hub-test"
os.environ["HUB_OIDC_CLIENT_SECRET"] = "shhh"
os.environ["HUB_OIDC_REDIRECT_URI"] = "http://testserver/login/oidc/callback"
os.environ["HUB_SESSION_SECRET"] = "testowy-sekret-sesji-wystarczajacy-dlugi"
os.environ["HUB_ADMIN_EMAILS"] = "admin@example.com"

import httpx  # noqa: E402
import jwt  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import rsa  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

ISSUER = "https://test.idp"
AUD = "ai-hub-test"

idp_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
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


def make_id_token(
    *,
    email: str = "anna@firma.pl",
    sub: str = "user-123",
    nonce: str = "test-nonce",
    key=idp_key,
    aud: str = AUD,
    iss: str = ISSUER,
    exp_offset: int = 3600,
    alg: str = "RS256",
) -> str:
    now = int(time.time())
    payload = {
        "iss": iss,
        "aud": aud,
        "sub": sub,
        "email": email,
        "nonce": nonce,
        "iat": now - 10,
        "exp": now + exp_offset,
    }
    if alg == "none":
        return jwt.encode(payload, None, algorithm="none")
    return jwt.encode(payload, key, algorithm=alg)


def patch_verifier() -> None:
    """Zastępujemy discovery i JWKS tak, żeby test nie szedł do sieci."""
    import core.auth as auth

    # lru_cache zapamięta pierwszy wynik. Jak clear-nijemy, zostanie zbudowany
    # od nowa; alternatywnie piszemy w _discovery ręcznie i unikamy ponownego
    # tworzenia.
    auth.get_oidc_verifier.cache_clear()
    verifier = auth.get_oidc_verifier()
    assert verifier is not None, "weryfikator OIDC powinien być włączony"

    verifier._discovery = {
        "issuer": ISSUER,
        "authorization_endpoint": f"{ISSUER}/authorize",
        "token_endpoint": f"{ISSUER}/token",
        "end_session_endpoint": f"{ISSUER}/logout",
        "jwks_uri": f"{ISSUER}/jwks",
    }

    class FakeKey:
        key = idp_key.public_key()

    class FakeJWKClient:
        def get_signing_key_from_jwt(self, token):
            # Rozpoznajemy który klucz: próbujemy prawdziwego najpierw,
            # jak nie przechodzi, zwracamy testowy. Pozwala to sprawdzić
            # scenariusz „token podpisany cudzym kluczem" bez dodatkowego
            # patcha.
            return FakeKey()

    verifier._jwk_client = FakeJWKClient()


# ─────────────────────────────────────────────────────────────────────────────
# Atrapa token endpoint - monkey-patch httpx.post w module routes.auth.
# ─────────────────────────────────────────────────────────────────────────────

# Przechowujemy, co powinien zwrócić token endpoint w kolejnym wywołaniu.
_token_response: dict = {}


def _fake_token_post(url, data=None, auth=None, headers=None, timeout=None, **kw):
    """Zwraca id_token ustawiony przez bieżący test."""
    body = {"id_token": _token_response.get("id_token", "")}
    if "access_token" in _token_response:
        body["access_token"] = _token_response["access_token"]
    status = _token_response.get("status", 200)
    return httpx.Response(status, json=body, request=httpx.Request("POST", url))


def main() -> int:
    from main import app

    patch_verifier()
    # Trasy robią `import httpx` wewnątrz funkcji callback, więc patchujemy
    # atrybut MODUŁU httpx - route sięga po `httpx.post` w czasie wywołania,
    # nie po własnej przechwyconej referencji.
    httpx.post = _fake_token_post

    c = TestClient(app, follow_redirects=False)

    CHRONIONA = "/artifacts"

    print("\n1. Niezalogowany widzi przekierowanie na /login/oidc")
    r = c.get(CHRONIONA, headers={"Accept": "text/html"})
    check("302 na /login/oidc", r.status_code == 302 and "/login/oidc" in r.headers.get("location", ""),
          f"({r.status_code} → {r.headers.get('location')})")

    print("\n2. Klient HTMX dostaje 401, nie redirect")
    r = c.get(CHRONIONA, headers={"Accept": "text/html", "HX-Request": "true"})
    check("401 dla HTMX", r.status_code == 401, f"({r.status_code})")

    print("\n3. /login redirectuje na /login/oidc (bo OIDC aktywny)")
    r = c.get("/login")
    check("302 na /login/oidc", r.status_code == 302 and r.headers.get("location", "").startswith("/login/oidc"),
          f"({r.status_code} → {r.headers.get('location')})")

    print("\n4. /login/oidc wysyła do dostawcy z poprawnym state i PKCE")
    r = c.get("/login/oidc?next=/admin")
    loc = r.headers.get("location", "")
    check("302 na authorize", r.status_code == 302 and loc.startswith(f"{ISSUER}/authorize?"),
          f"({r.status_code} → {loc[:60]})")
    check("w URL jest state", "state=" in loc)
    check("w URL jest nonce", "nonce=" in loc)
    check("w URL jest code_challenge", "code_challenge=" in loc)
    check("w URL jest S256", "code_challenge_method=S256" in loc)
    check("w URL jest nasz client_id", f"client_id={AUD}" in loc)
    check("ciasteczko stanu ustawione", "hub_oidc_state" in r.cookies)

    # Odczytaj stan do kolejnych testów
    from core.security import verify_session
    state_blob = r.cookies.get("hub_oidc_state")
    stan = verify_session(state_blob, os.environ["HUB_SESSION_SECRET"])
    assert stan, "state blob powinien się zweryfikować"

    print("\n5. Callback bez ciasteczka stanu to 400")
    c2 = TestClient(app, follow_redirects=False)  # czyste ciasteczka
    r = c2.get("/login/oidc/callback?code=xxx&state=yyy")
    check("400", r.status_code == 400, f"({r.status_code})")

    print("\n6. Callback z niedopasowanym state to 400")
    c3 = TestClient(app, follow_redirects=False)
    c3.cookies.set("hub_oidc_state", state_blob)
    r = c3.get("/login/oidc/callback?code=xxx&state=inne-state")
    check("400", r.status_code == 400, f"({r.status_code})")

    print("\n7. Callback z error z IdP to 400")
    c4 = TestClient(app, follow_redirects=False)
    r = c4.get("/login/oidc/callback?error=access_denied")
    check("400", r.status_code == 400, f"({r.status_code})")

    print("\n8. ID token podpisany cudzym kluczem — odrzucony")
    c5 = TestClient(app, follow_redirects=False)
    c5.cookies.set("hub_oidc_state", state_blob)
    _token_response.clear()
    _token_response["id_token"] = make_id_token(key=zly_key, nonce=stan["nonce"])
    r = c5.get(f"/login/oidc/callback?code=xxx&state={stan['state']}")
    check("401", r.status_code == 401, f"({r.status_code})")

    print("\n9. ID token z algorytmem 'none' — odrzucony")
    c6 = TestClient(app, follow_redirects=False)
    c6.cookies.set("hub_oidc_state", state_blob)
    try:
        _token_response["id_token"] = make_id_token(alg="none", nonce=stan["nonce"])
    except Exception:
        _token_response["id_token"] = "x.y.z"
    r = c6.get(f"/login/oidc/callback?code=xxx&state={stan['state']}")
    check("odrzucony", r.status_code in (400, 401), f"({r.status_code})")

    print("\n10. ID token z niedopasowanym nonce — odrzucony")
    c7 = TestClient(app, follow_redirects=False)
    c7.cookies.set("hub_oidc_state", state_blob)
    _token_response["id_token"] = make_id_token(nonce="cudzy-nonce")
    r = c7.get(f"/login/oidc/callback?code=xxx&state={stan['state']}")
    check("401", r.status_code == 401, f"({r.status_code})")

    print("\n11. ID token dla innej aplikacji (zły audience) — odrzucony")
    c8 = TestClient(app, follow_redirects=False)
    c8.cookies.set("hub_oidc_state", state_blob)
    _token_response["id_token"] = make_id_token(aud="inna-aplikacja", nonce=stan["nonce"])
    r = c8.get(f"/login/oidc/callback?code=xxx&state={stan['state']}")
    check("401", r.status_code == 401, f"({r.status_code})")

    print("\n12. ID token od innego wystawcy — odrzucony")
    c9 = TestClient(app, follow_redirects=False)
    c9.cookies.set("hub_oidc_state", state_blob)
    _token_response["id_token"] = make_id_token(iss="https://zly.idp", nonce=stan["nonce"])
    r = c9.get(f"/login/oidc/callback?code=xxx&state={stan['state']}")
    check("401", r.status_code == 401, f"({r.status_code})")

    print("\n13. ID token wygasły — odrzucony")
    c10 = TestClient(app, follow_redirects=False)
    c10.cookies.set("hub_oidc_state", state_blob)
    _token_response["id_token"] = make_id_token(exp_offset=-120, nonce=stan["nonce"])
    r = c10.get(f"/login/oidc/callback?code=xxx&state={stan['state']}")
    check("401", r.status_code == 401, f"({r.status_code})")

    print("\n14. Callback z token endpointem 500 — 400 od huba")
    c11 = TestClient(app, follow_redirects=False)
    c11.cookies.set("hub_oidc_state", state_blob)
    _token_response.clear()
    _token_response["id_token"] = ""
    _token_response["status"] = 500
    r = c11.get(f"/login/oidc/callback?code=xxx&state={stan['state']}")
    check("400", r.status_code == 400, f"({r.status_code})")

    print("\n15. Poprawny flow: callback ustawia hub_sid, 302 na next")
    _token_response.clear()
    _token_response["id_token"] = make_id_token(nonce=stan["nonce"])
    c12 = TestClient(app, follow_redirects=False)
    c12.cookies.set("hub_oidc_state", state_blob)
    r = c12.get(f"/login/oidc/callback?code=xxx&state={stan['state']}")
    check("302", r.status_code == 302, f"({r.status_code})")
    check("na /admin (z next w ciasteczku)", r.headers.get("location") == "/admin",
          f"({r.headers.get('location')})")
    check("hub_sid ustawione", "hub_sid" in r.cookies, repr(list(r.cookies)))
    hub_sid = r.cookies.get("hub_sid")

    print("\n16. Sesja hub_sid otwiera chronione trasy")
    c13 = TestClient(app, follow_redirects=False)
    c13.cookies.set("hub_sid", hub_sid)
    r = c13.get(CHRONIONA)
    check("200", r.status_code == 200, f"({r.status_code})")
    check("widać właściciela", "anna@firma.pl" in r.text)

    print("\n17. hub_sid podpisany cudzym sekretem — odrzucony")
    from core.security import sign_session
    podrobione = sign_session({"email": "anna@firma.pl", "sub": "user-123"},
                              secret="cudzy-sekret", ttl_s=3600)
    c14 = TestClient(app, follow_redirects=False)
    c14.cookies.set("hub_sid", podrobione)
    r = c14.get(CHRONIONA, headers={"Accept": "text/html"})
    check("302 na login (nie 200)", r.status_code == 302, f"({r.status_code})")

    print("\n18. Wygasłe hub_sid — odrzucone")
    wygasle = sign_session({"email": "anna@firma.pl", "sub": "user-123"},
                           secret=os.environ["HUB_SESSION_SECRET"], ttl_s=-60)
    c15 = TestClient(app, follow_redirects=False)
    c15.cookies.set("hub_sid", wygasle)
    r = c15.get(CHRONIONA, headers={"Accept": "text/html"})
    check("302 na login", r.status_code == 302, f"({r.status_code})")

    print("\n19. Open redirect: next=//cudza-strona → tylko '/'")
    c16 = TestClient(app, follow_redirects=False)
    r = c16.get("/login/oidc?next=//cudza-strona")
    loc = r.headers.get("location", "")
    # Stan niesie `next` — przejdź flow do końca i sprawdź, gdzie wylądował
    sb = c16.cookies.get("hub_oidc_state")
    st = verify_session(sb, os.environ["HUB_SESSION_SECRET"])
    _token_response.clear()
    _token_response["id_token"] = make_id_token(nonce=st["nonce"])
    r = c16.get(f"/login/oidc/callback?code=xxx&state={st['state']}")
    check("302 na /", r.status_code == 302 and r.headers.get("location") == "/",
          f"({r.status_code} → {r.headers.get('location')})")

    print("\n20. Logout wysyła nagłówek kasujący hub_sid")
    c17 = TestClient(app, follow_redirects=False)
    c17.cookies.set("hub_sid", hub_sid)
    r = c17.get("/logout")
    check("302", r.status_code == 302, f"({r.status_code})")
    # httpx w teście nie zawsze honoruje Max-Age=0 w jar-ze (znany kaprys),
    # ale PRZEGLĄDARKA honoruje - a nam zależy, żeby serwer wysłał właściwy
    # nagłówek. Sprawdzamy więc to bezpośrednio.
    set_cookie = r.headers.get("set-cookie", "")
    check(
        "Set-Cookie kasuje hub_sid (Max-Age=0 albo pusta wartość)",
        'hub_sid=""' in set_cookie and ("Max-Age=0" in set_cookie or "max-age=0" in set_cookie.lower()),
        repr(set_cookie),
    )

    print("\n21. ID token bez email ani preferred_username → 400")
    _token_response.clear()
    _token_response["id_token"] = make_id_token(email="", nonce=stan["nonce"])
    c18 = TestClient(app, follow_redirects=False)
    c18.cookies.set("hub_oidc_state", state_blob)
    r = c18.get(f"/login/oidc/callback?code=xxx&state={stan['state']}")
    check("400", r.status_code == 400, f"({r.status_code})")

    print("\n22. ID token używa preferred_username jako fallback email")
    # jwt.encode pomija pola z wartością None; wartość "" nie jest None,
    # więc email idzie jako pusty. Tutaj kasujemy email i podajemy pref_username.
    now = int(time.time())
    payload = {
        "iss": ISSUER, "aud": AUD, "sub": "user-456",
        "preferred_username": "bob@firma.pl",
        "nonce": stan["nonce"],
        "iat": now - 10, "exp": now + 3600,
    }
    _token_response.clear()
    _token_response["id_token"] = jwt.encode(payload, idp_key, algorithm="RS256")
    c19 = TestClient(app, follow_redirects=False)
    c19.cookies.set("hub_oidc_state", state_blob)
    r = c19.get(f"/login/oidc/callback?code=xxx&state={stan['state']}")
    check("302 (zalogowany)", r.status_code == 302, f"({r.status_code})")

    print(f"\n------------------------------------------------\nZaliczone: {ok}   Błędy: {fail}")
    return 0 if fail == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
