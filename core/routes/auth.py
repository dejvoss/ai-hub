"""Logowanie - deweloperskie, OIDC (Pocket ID), i jedno wylogowanie dla obu."""
from __future__ import annotations

import base64
import hashlib
import json
import logging
import secrets
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from core.auth import HUB_SID_COOKIE, Identity, get_oidc_verifier, get_or_create_user
from core.config import get_settings
from core.db import get_db
from core.quota import get_entitlement, grant
from core.registry import load_apps
from core.security import sign_session
from core.web import render

log = logging.getLogger(__name__)

settings = get_settings()

router = APIRouter()

# Nazwy ciasteczek. Osobne dla OIDC, bo state/nonce/verifier żyją 10 minut
# i są wyrzucane po wymianie - nie ma po co mieszać ich do długowiecznej sesji.
OIDC_STATE_COOKIE = "hub_oidc_state"
OIDC_STATE_TTL_S = 600         # 10 min na wymianę - dłużej nie ma po co
SESSION_TTL_S = 7 * 24 * 3600  # tydzień. Odnawiamy przy aktywności (sliding).
# Próg, poniżej którego odnawiamy ciasteczko. Dzień zapasu, żeby user, który
# wraca po tygodniu, nie musiał logować się w połowie pracy.
SESSION_RENEW_IF_LESS_THAN_S = 24 * 3600


def bezpieczny_powrot(cel: str | None) -> str:
    """Dokąd wolno wrócić po zalogowaniu. Wszystko podejrzane -> "/".

    Adres przychodzi z paska przeglądarki, czyli od użytkownika, a po
    zalogowaniu robimy na niego przekierowanie - bez tego filtra link
    `/login?next=https://cudza-strona` wyprowadzałby zalogowanego człowieka
    na obcą witrynę z naszego adresu (open redirect). Przepuszczamy wyłącznie
    ścieżki lokalne: jeden ukośnik na początku, bez schematu i bez `//`,
    które przeglądarka czyta jako adres protokoło-zależny.
    """
    cel = (cel or "").strip()
    if not cel.startswith("/") or cel.startswith("//") or cel.startswith("/\\"):
        return "/"
    if "://" in cel or "\\" in cel or any(z in cel for z in "\r\n"):
        return "/"
    return cel


def _dev_login_available() -> bool:
    """Logowanie deweloperskie jest martwe, gdy działa mocny strażnik (CF/OIDC) -
    inaczej byłoby obejściem uwierzytelniania."""
    return settings.dev_login and not settings.cf_enabled and not settings.oidc_enabled


def _b64url(dane: bytes) -> str:
    """base64url bez wypełnienia - tak, jak oczekuje OIDC/OAuth."""
    return base64.urlsafe_b64encode(dane).rstrip(b"=").decode("ascii")


def _pkce_challenge(verifier: str) -> str:
    return _b64url(hashlib.sha256(verifier.encode("ascii")).digest())


def _ustaw_hub_sid(response, email: str, sub: str | None, *, secure: bool) -> None:
    """Jedno miejsce ustawiające ciasteczko sesji, żeby flagi były spójne."""
    token = sign_session(
        {"email": email, "sub": sub}, settings.session_secret, ttl_s=SESSION_TTL_S,
    )
    response.set_cookie(
        HUB_SID_COOKIE, token,
        max_age=SESSION_TTL_S,
        httponly=True,
        secure=secure,
        samesite="lax",
        path="/",
    )


def _request_is_https(request: Request) -> bool:
    """Czy klient woła nas po HTTPS. W teście SessionMiddleware potrafi iść
    po HTTP, w produkcji ZAWSZE HTTPS - stąd miękkie wykrycie, nie flaga
    z configu."""
    return request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"


# ─────────────────────────────────────────────────────────────────────────────
# Dev login - jak było. W trybie OIDC albo CF ta trasa przekieruje na właściwy
# flow (patrz brak_logowania w main.py), więc ten formularz pojawia się
# wyłącznie lokalnie.
# ─────────────────────────────────────────────────────────────────────────────

@router.get("/login", response_class=HTMLResponse)
def login_form(request: Request, next: str = ""):
    # Gdy OIDC jest włączone, „zaloguj" ma prowadzić do Pocket ID, a nie do
    # strony z formularzem, który i tak jest wyłączony. 302 bierze się stąd,
    # że klikasz link <a href=/login> i spodziewasz się zalogowania, nie nagiego
    # komunikatu.
    if settings.oidc_enabled:
        cel = bezpieczny_powrot(next)
        return RedirectResponse(f"/login/oidc?next={cel}", status_code=302)
    if not _dev_login_available():
        return HTMLResponse(
            "<h1>401</h1><p>Dostęp wyłącznie przez Cloudflare Access.</p>",
            status_code=401,
        )
    return render(request, "login.html", {
        "request": request, "profile": settings.profile,
        "powrot": bezpieczny_powrot(next),
    })


@router.post("/login")
def login(request: Request, email: str = Form(...), next: str = Form(""),
          db: Session = Depends(get_db)):
    if not _dev_login_available():
        return HTMLResponse("Logowanie deweloperskie wyłączone", status_code=403)
    user = get_or_create_user(db, email)
    # nowy user dostaje domyślne limity na wszystkie apki - to jest polityka
    # demo. W produkcji nadawaj dostęp świadomie w panelu admina.
    for slug in load_apps():
        if get_entitlement(db, user, slug) is None:
            grant(db, user, slug)
    request.session["email"] = user.email
    return RedirectResponse(bezpieczny_powrot(next), status_code=302)


# ─────────────────────────────────────────────────────────────────────────────
# OIDC - trzy trasy: start, callback, logout. Każda zamyka się w jednej
# odpowiedzi HTTP, nic nie trzymamy w sesji serwera: state i PKCE jadą
# w krótkim, podpisanym ciasteczku.
# ─────────────────────────────────────────────────────────────────────────────

@router.get("/login/oidc")
def login_oidc(request: Request, next: str = ""):
    """Start OIDC - 302 do dostawcy z poprawnym state/nonce/PKCE."""
    if not settings.oidc_enabled:
        return HTMLResponse("OIDC nie jest włączony", status_code=404)

    verifier_obj = get_oidc_verifier()
    assert verifier_obj is not None  # oidc_enabled implikuje to

    state = secrets.token_urlsafe(32)
    nonce = secrets.token_urlsafe(32)
    # 64 bajty = 86 znaków base64url, dobrze powyżej minimum 43 z RFC 7636.
    code_verifier = _b64url(secrets.token_bytes(64))
    code_challenge = _pkce_challenge(code_verifier)

    params = {
        "client_id": settings.oidc_client_id,
        "response_type": "code",
        "scope": "openid profile email",
        "redirect_uri": settings.oidc_redirect_uri,
        "state": state,
        "nonce": nonce,
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
    }
    try:
        url = f"{verifier_obj.authorize_endpoint()}?{urlencode(params)}"
    except Exception as e:
        log.exception("OIDC discovery padło: %s", e)
        return HTMLResponse(
            "<h1>OIDC niedostępny</h1><p>Nie udało się pobrać konfiguracji "
            f"dostawcy ({settings.oidc_issuer}). Spróbuj za chwilę.</p>",
            status_code=503,
        )

    cel = bezpieczny_powrot(next)
    # State+nonce+verifier+next wrzucamy w JSON-ie w podpisanym ciasteczku.
    # Alternatywa (storage po stronie serwera) wymagałaby trzymania stanu
    # krzyżującego się z workerami uvicorna - a tu wszystko mieści się
    # w podpisanym blobie, który albo jest, albo go nie ma.
    stan = sign_session(
        {"state": state, "nonce": nonce, "cv": code_verifier, "next": cel},
        settings.session_secret, ttl_s=OIDC_STATE_TTL_S,
    )
    response = RedirectResponse(url, status_code=302)
    response.set_cookie(
        OIDC_STATE_COOKIE, stan,
        max_age=OIDC_STATE_TTL_S,
        httponly=True,
        secure=_request_is_https(request),
        samesite="lax",
        path="/",
    )
    return response


@router.get("/login/oidc/callback")
def login_oidc_callback(
    request: Request,
    code: str = "",
    state: str = "",
    error: str = "",
    error_description: str = "",
    db: Session = Depends(get_db),
):
    """Callback z Pocket ID - walidacja state, wymiana code, ustawienie sesji."""
    if not settings.oidc_enabled:
        return HTMLResponse("OIDC nie jest włączony", status_code=404)

    if error:
        # Użytkownik kliknął „odmów", albo IdP odrzucił z własnego powodu.
        # Nie pokazujemy error_description bez filtra - przychodzi z IdP,
        # ale lepiej unikać wklejania surowego tekstu na stronę.
        log.info("OIDC callback z błędem: %s", error)
        return HTMLResponse(
            f"<h1>Logowanie przerwane</h1><p>Dostawca zwrócił błąd: {error}</p>"
            '<p><a href="/">Wróć</a></p>',
            status_code=400,
        )

    stan_blob = request.cookies.get(OIDC_STATE_COOKIE)
    if not stan_blob:
        # Trzymamy stan w ciasteczku 10 min. Brak = albo wygasło, albo ktoś
        # trafił tu bez /login/oidc.
        return HTMLResponse(
            "<h1>Sesja logowania wygasła</h1>"
            '<p><a href="/login">Spróbuj jeszcze raz</a></p>',
            status_code=400,
        )
    from core.security import verify_session as _vs  # wyrwane dla czytelności
    stan = _vs(stan_blob, settings.session_secret)
    if not stan or stan.get("state") != state:
        log.warning("OIDC callback: niedopasowany state (%s)", bool(stan))
        return HTMLResponse("Niedopasowany state - próba CSRF?", status_code=400)

    verifier_obj = get_oidc_verifier()
    assert verifier_obj is not None

    # Wymiana kodu na tokeny.
    import httpx
    try:
        r = httpx.post(
            verifier_obj.token_endpoint(),
            data={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": settings.oidc_redirect_uri,
                "client_id": settings.oidc_client_id,
                "client_secret": settings.oidc_client_secret,
                "code_verifier": stan["cv"],
            },
            auth=(settings.oidc_client_id, settings.oidc_client_secret),
            headers={"Accept": "application/json"},
            timeout=httpx.Timeout(15.0, connect=10.0),
        )
    except Exception as e:
        log.exception("OIDC token endpoint nieosiągalny: %s", e)
        return HTMLResponse(
            f"<h1>Dostawca OIDC nie odpowiedział</h1><p>{type(e).__name__}</p>",
            status_code=502,
        )
    if r.status_code != 200:
        log.warning("OIDC token endpoint zwrócił %s: %s", r.status_code, r.text[:300])
        return HTMLResponse("Wymiana kodu nie powiodła się", status_code=400)

    tokens = r.json()
    id_token = tokens.get("id_token")
    if not id_token:
        log.warning("OIDC: odpowiedź token endpoint bez id_token")
        return HTMLResponse("Odpowiedź dostawcy bez ID tokena", status_code=400)

    claims = verifier_obj.verify(id_token, nonce=stan["nonce"])
    if not claims:
        return HTMLResponse("ID token nie przeszedł weryfikacji", status_code=401)

    # Email bywa w userinfo, nie w ID tokenie, ale Pocket ID stawia go wprost.
    # Scope `email` powinien to zagwarantować - jak nie ma, domyślnie używamy
    # preferred_username; jeśli i tego brak, odmawiamy, bo /admin indeksuje
    # po mailu.
    email = (claims.get("email")
             or claims.get("preferred_username")
             or "").strip().lower()
    if not email:
        log.warning("ID token OIDC bez email/preferred_username")
        return HTMLResponse(
            "<h1>Brakuje adresu e-mail</h1>"
            "<p>Twój dostawca OIDC nie wysłał maila - admin musi dodać scope "
            "<code>email</code> w konfiguracji klienta.</p>",
            status_code=400,
        )

    ident = Identity(email=email, sub=claims["sub"])
    user = get_or_create_user(db, ident)

    cel = bezpieczny_powrot(stan.get("next"))
    response = RedirectResponse(cel, status_code=302)
    _ustaw_hub_sid(response, email=user.email, sub=user.sub, secure=_request_is_https(request))
    # Kasujemy stan logowania - zrobił już swoje.
    response.delete_cookie(OIDC_STATE_COOKIE, path="/")
    log.info("OIDC: zalogowany %s", user.email)
    return response


# ─────────────────────────────────────────────────────────────────────────────
# Wylogowanie - wspólne dla wszystkich trybów.
# ─────────────────────────────────────────────────────────────────────────────

@router.get("/logout")
def logout(request: Request):
    """Kasuje ciasteczka huba. Jeśli OIDC udostępnia end_session_endpoint,
    przekierowuje tam - żeby po wylogowaniu znikało też logowanie IdP, a nie
    zostawało jako „ja się wylogowałem, a Pocket ID dalej mnie pamięta"."""
    docelowo = "/"
    if settings.oidc_enabled:
        verifier_obj = get_oidc_verifier()
        try:
            end = verifier_obj.end_session_endpoint() if verifier_obj else None
        except Exception:
            # Discovery padło - lokalne wylogowanie jest nadal ważne, więc
            # nie przerywamy.
            end = None
        if end:
            # id_token_hint byłby tu właściwy, ale trzymalibyśmy go w sesji
            # tylko po to; pomijamy, większość dostawców (Pocket ID włącznie)
            # przyjmuje też logout bez niego.
            docelowo = end
    response = RedirectResponse(docelowo, status_code=302)
    response.delete_cookie(HUB_SID_COOKIE, path="/")
    request.session.clear()
    return response
