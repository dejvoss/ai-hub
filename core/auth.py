"""Tożsamość użytkownika.

Cztery tryby, sprawdzane w tej kolejności. Pierwszy pasujący wygrywa:

  1. OIDC - ciasteczko `hub_sid` (JWT podpisany kluczem huba, HS256) ustawione
     po poprawnym flow /login/oidc + /login/oidc/callback. To jest tryb, który
     zostanie, gdy zdejmiemy Cloudflare Access.

  2. Cloudflare Access - podpis JWT weryfikowany kryptograficznie. Włącza się
     przez HUB_CF_TEAM_DOMAIN + HUB_CF_AUD. W okresie przejściowym żyje
     równolegle z OIDC: brzeg (tunel + Access) i hub (OIDC) uwierzytelniają
     niezależnie. Przy wyłączeniu Access ta gałąź znika.

  3. Zaufanie nagłówkowi (HUB_TRUST_EMAIL_HEADER=1) - awaryjne, niezalecane.
     Bezpieczne wyłącznie wtedy, gdy do kontenera nie da się dosięgnąć inaczej
     niż przez tunel. To założenie o sieci, nie o kodzie.

  4. Logowanie deweloperskie - ciasteczko z formularza, bez hasła. Tylko lokalnie.

Hub nadal nie przechowuje haseł. Odpowiada na pytanie „co ten user może", ale
nadal sam sprawdza, czy to naprawdę on - i teraz w DWÓCH miejscach naraz.
"""
from __future__ import annotations

import logging
from functools import lru_cache

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from core.config import get_settings
from core.db import get_db
from core.models import User
from core.security import CloudflareAccessVerifier, OIDCVerifier, verify_session

log = logging.getLogger(__name__)

CF_EMAIL_HEADER = "cf-access-authenticated-user-email"
CF_JWT_HEADER = "cf-access-jwt-assertion"
CF_JWT_COOKIE = "CF_Authorization"

# Ciasteczko sesji OIDC - inne niż SessionMiddleware, bo SessionMiddleware
# służy do krótkotrwałych rzeczy (flash, CSRF przy formularzach), a tu
# trzymamy tożsamość na dni.
HUB_SID_COOKIE = "hub_sid"


@lru_cache
def get_verifier() -> CloudflareAccessVerifier | None:
    s = get_settings()
    if not s.cf_enabled:
        return None
    return CloudflareAccessVerifier(s.cf_team_domain, s.cf_aud)


@lru_cache
def get_oidc_verifier() -> OIDCVerifier | None:
    s = get_settings()
    if not s.oidc_enabled:
        return None
    return OIDCVerifier(s.oidc_issuer, s.oidc_client_id)


def warn_about_configuration() -> None:
    """Wołane przy starcie - żeby niebezpieczna konfiguracja nie przeszła niezauważona."""
    s = get_settings()
    if s.oidc_enabled:
        log.info("Uwierzytelnianie: OIDC (issuer=%s), podpis JWT weryfikowany", s.oidc_issuer)
    if s.cf_enabled:
        log.info("Uwierzytelnianie: Cloudflare Access, podpis JWT weryfikowany")
    if s.oidc_enabled and s.cf_enabled:
        log.info("Oba strażnicy aktywni - okres przejściowy. hub_sid (OIDC) bije CF JWT.")
    if s.dev_login and (s.oidc_enabled or s.cf_enabled):
        log.warning(
            "HUB_DEV_LOGIN jest włączone razem z OIDC/CF - "
            "logowanie deweloperskie zostanie zignorowane"
        )

    if not (s.oidc_enabled or s.cf_enabled):
        if s.trust_email_header:
            log.warning(
                "UWAGA: hub ufa nagłówkowi %s bez weryfikacji podpisu. "
                "Ktokolwiek dosięgnie kontenera bezpośrednio, może podać się za "
                "dowolnego użytkownika, w tym administratora. Ustaw HUB_CF_TEAM_DOMAIN "
                "+ HUB_CF_AUD albo HUB_OIDC_*, żeby włączyć weryfikację JWT.",
                CF_EMAIL_HEADER,
            )
        if s.dev_login:
            log.warning("Uwierzytelnianie: tryb deweloperski (bez hasła) - nie używaj na produkcji")
    # przypadek „żaden tryb nieaktywny" nie może tu dotrzeć -
    # Settings.validate() odmawia startu wcześniej


# Co zwracamy z identify(): pojedynczy fakt o kliencie, w jednej postaci,
# niezależnie od trybu. Tuple zamiast dicta, żeby odbiorcy nie pisali kluczy
# na sucho.
#
# - email: zawsze obecny, lowercased
# - sub: stabilny identyfikator od IdP (OIDC) albo None (CF, dev)
class Identity:
    __slots__ = ("email", "sub")

    def __init__(self, email: str, sub: str | None = None):
        self.email = email.strip().lower()
        self.sub = sub


def identify(request: Request) -> Identity | None:
    """Zwraca zweryfikowaną tożsamość albo None. Bez wyjątków, bez ustępstw."""
    s = get_settings()

    # 1. OIDC przez hub_sid - WYGRYWA, bo to przyszłość, a CF na brzegu
    # może być tylko po to, żeby w ogóle przepuścić do huba. Jeśli ktoś przeszedł
    # przez Pocket ID, mamy stabilny sub i nie ma po co pytać Cloudflare'a.
    if s.oidc_enabled:
        sid = request.cookies.get(HUB_SID_COOKIE)
        if sid:
            claims = verify_session(sid, s.session_secret)
            if claims and claims.get("email"):
                return Identity(email=claims["email"], sub=claims.get("sub"))
            # Ciasteczko nie przeszło - NIE schodzimy do dev-login, inaczej
            # ktoś dopisujący sid=cokolwiek omijałby całą walidację przez
            # fallback. Schodzimy do pozostałych ścieżek dopiero, gdy
            # ciasteczka w ogóle nie było.

    # 2. Cloudflare Access - działa równolegle z OIDC w okresie przejściowym.
    verifier = get_verifier()
    if verifier is not None:
        token = request.headers.get(CF_JWT_HEADER) or request.cookies.get(CF_JWT_COOKIE)
        if token:
            claims = verifier.verify(token)
            if claims and claims.get("email"):
                # CF nie daje stabilnego sub - identyfikacja po mailu.
                return Identity(email=claims["email"])

    # 3. Zaufanie nagłówkowi - tylko gdy ŻADEN mocny strażnik nie jest aktywny.
    # Przy włączonym OIDC lub CF nie wolno schodzić, bo klient bez tokenu ma
    # dostać odmowę, nie ominąć weryfikację przez dopisanie nagłówka.
    if not (s.oidc_enabled or s.cf_enabled):
        if s.trust_email_header:
            email = request.headers.get(CF_EMAIL_HEADER)
            if email:
                return Identity(email=email)
        if s.dev_login:
            email = request.session.get("email")
            if email:
                return Identity(email=email)

    return None


def get_or_create_user(db: Session, identity: Identity | str) -> User:
    """Dopasuj użytkownika po sub (jeśli jest) albo po mailu; utwórz, gdy brak.

    Pre-utworzone wiersze (zaproszone w `/admin` przez admina) mają sub=NULL
    i email - przy pierwszym OIDC callbacku dopisujemy im sub, zamiast
    tworzyć drugi wiersz dla tego samego człowieka.
    """
    # Zgodność wsteczna z wołaniem po stringu (dev-login, testy).
    if isinstance(identity, str):
        identity = Identity(email=identity)

    settings = get_settings()
    email = identity.email
    is_admin = email in settings.admin_emails

    user: User | None = None
    if identity.sub:
        user = db.query(User).filter(User.sub == identity.sub).one_or_none()
    if user is None:
        user = db.query(User).filter(User.email == email).one_or_none()

    if user is None:
        user = User(email=email, sub=identity.sub, is_admin=is_admin)
        db.add(user)
        db.commit()
        return user

    # Uzupełnij pola, które się rozjechały między IdP a bazą.
    zmiany = False
    if identity.sub and user.sub != identity.sub:
        # Pre-utworzone konto dostaje swój sub przy pierwszym logowaniu.
        # Konflikt (inny człowiek z tym samym mailem i innym sub) zostawiamy
        # bazie - UNIQUE na sub tego nie przepuści.
        user.sub = identity.sub
        zmiany = True
    if user.email != email:
        # Pocket ID potrafi zmienić mail, sub zostaje - idziemy za sub.
        user.email = email
        zmiany = True
    if user.is_admin != is_admin:
        # HUB_ADMIN_EMAILS jest źródłem prawdy przy każdym logowaniu.
        # Bez tego dopisanie kogoś do listy nie zadziałałoby dla konta,
        # które już istnieje - a odebranie uprawnień nie zadziałałoby wcale.
        user.is_admin = is_admin
        zmiany = True
    if zmiany:
        db.commit()
    return user


def current_user_optional(
    request: Request, db: Session = Depends(get_db)
) -> User | None:
    ident = identify(request)
    return get_or_create_user(db, ident) if ident else None


def current_user(user: User | None = Depends(current_user_optional)) -> User:
    if user is None:
        raise HTTPException(status_code=401, detail="Wymagane logowanie")
    return user


def require_admin(user: User = Depends(current_user)) -> User:
    if not user.is_admin:
        raise HTTPException(status_code=403, detail="Tylko administrator")
    return user
