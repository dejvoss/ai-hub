"""Weryfikacja tożsamości z Cloudflare Access ORAZ z dowolnego dostawcy OIDC.

Oba przypadki sprowadzają się do tego samego: dostawca wystawia podpisany
JWT, my sprawdzamy podpis jego kluczem publicznym (JWKS), odbiorcę (aud)
i wystawcę (iss). Różni się tylko miejsce, skąd klucze pobieramy i gdzie
siedzi token w żądaniu.

Dlaczego nie wystarczy nagłówek Cf-Access-Authenticated-User-Email:
nagłówek to zwykły tekst, który każdy może dopisać do żądania. Jest wiarygodny
wyłącznie wtedy, gdy do kontenera NIE DA SIĘ dosięgnąć inaczej niż przez tunel
Cloudflare. To założenie o sieci, nie o kodzie - psuje się przy źle ustawionej
zaporze, przy innym kontenerze w tej samej sieci dockerowej albo gdy wycieknie
adres IP origin. Wtedy jeden nagłówek czyni z dowolnej osoby administratora.

Podpisu JWT nie da się podrobić bez klucza prywatnego dostawcy.
"""
from __future__ import annotations

import logging
import time

log = logging.getLogger(__name__)

# Własny User-Agent przy ruchu do IdP. Domyślne UA httpx i urllib
# (`python-httpx/...`, `Python-urllib/3.x`) bywają odrzucane przez Cloudflare
# Bot Fight Mode / WAF na brzegu dostawcy jako "podejrzany bot" - mimo że to
# standardowe wywołanie protokołu. Hub jako zidentyfikowany klient OIDC
# przechodzi bez problemu.
_UA = "ai-hub/1.0 (+OIDC client)"


class CloudflareAccessVerifier:
    def __init__(self, team_domain: str, audience: str):
        self.team_domain = self._normalize(team_domain)
        self.issuer = f"https://{self.team_domain}"
        self.certs_url = f"{self.issuer}/cdn-cgi/access/certs"
        self.audience = audience
        self._jwk_client = None

    @staticmethod
    def _normalize(team_domain: str) -> str:
        d = team_domain.strip().replace("https://", "").replace("http://", "").strip("/")
        # przyjmujemy zarówno "mojzespol", jak i "mojzespol.cloudflareaccess.com"
        return d if "." in d else f"{d}.cloudflareaccess.com"

    @property
    def jwk_client(self):
        if self._jwk_client is None:
            from jwt import PyJWKClient

            # klucze publiczne są pobierane raz i trzymane w pamięci
            self._jwk_client = PyJWKClient(self.certs_url, cache_keys=True, lifespan=3600)
        return self._jwk_client

    def verify(self, token: str) -> dict | None:
        """Zwraca claims, jeśli token jest prawdziwy. W każdym innym wypadku None.

        Zamykamy na głucho: brak tokenu, zły podpis, zły odbiorca, wygaśnięcie -
        wszystko kończy się odmową, nigdy przepuszczeniem.
        """
        import jwt

        try:
            signing_key = self.jwk_client.get_signing_key_from_jwt(token)
            claims = jwt.decode(
                token,
                signing_key.key,
                algorithms=["RS256"],          # nigdy "none" ani HS256
                audience=self.audience,        # token dla innej aplikacji ma być odrzucony
                issuer=self.issuer,
                options={"require": ["exp", "iat", "aud", "iss"]},
            )
        except Exception as e:
            log.warning("Odrzucono token Cloudflare Access: %s: %s", type(e).__name__, e)
            return None

        if not claims.get("email"):
            log.warning("Token Cloudflare Access bez adresu e-mail w claims")
            return None
        return claims


class OIDCVerifier:
    """Weryfikator ID tokena OIDC. Pocket ID, Keycloak, Authentik - cokolwiek, co
    mówi standardowym OIDC-iem.

    Konfiguracja minimalna: `issuer` i `client_id`. Resztę URL-i (authorization,
    token, jwks, end_session, userinfo) pobieramy z discovery pod
    `{issuer}/.well-known/openid-configuration`. Jedno źródło prawdy po stronie
    IdP, bez kopii w naszym configu, która się rozjedzie przy pierwszej
    zmianie po tamtej stronie.

    Odporność na zamulony IdP: discovery pobieramy raz na proces i cache'ujemy
    - inaczej każda walidacja tokena biłaby po sieci. JWKS przez PyJWKClient
    z osobnym TTL (jak w weryfikatorze CF).
    """

    def __init__(self, issuer: str, audience: str):
        # Istotne, że normalizujemy ".../" → "..." - inaczej iss z tokena
        # (który jest zwykle BEZ końcowego ukośnika) nie dopasowałby się do
        # naszej wartości i walidacja padałaby bez jasnego powodu.
        self.issuer = issuer.rstrip("/")
        self.audience = audience
        self._discovery: dict | None = None
        self._jwk_client = None

    @property
    def discovery(self) -> dict:
        """Metadata dostawcy. Cache w pamięci procesu - zmiana URL-i po stronie
        IdP wymaga restartu huba, i to jest w porządku: endpointy się nie
        zmieniają, a kontrola nad tym, gdzie idzie nasz wymień-kodu-na-token,
        to też bezpieczeństwo."""
        if self._discovery is None:
            import httpx

            # Timeout z osobnej stałej z base.py byłby idealny, ale security.py
            # nie importuje providerów - stąd ustawione wprost. 10 s na połączenie,
            # 15 s na całość: discovery to jeden plik JSON.
            r = httpx.get(
                f"{self.issuer}/.well-known/openid-configuration",
                timeout=httpx.Timeout(15.0, connect=10.0),
                headers={"User-Agent": _UA},
            )
            r.raise_for_status()
            self._discovery = r.json()
            # Spójność iss: discovery mówi, co IdP uważa za swoje własne
            # wystawienie. Jeśli różni się od tego, co wpisaliśmy, to coś
            # jest rozjechane (najczęściej końcowy `/` albo literówka
            # w domenie). Bez tego tokeny będą odrzucane „z niewiadomego
            # powodu" przez miesiąc.
            iss_discovery = (self._discovery.get("issuer") or "").rstrip("/")
            if iss_discovery and iss_discovery != self.issuer:
                log.warning(
                    "Issuer z discovery (%s) różni się od skonfigurowanego (%s). "
                    "Tokeny mogą być odrzucane.",
                    iss_discovery, self.issuer,
                )
        return self._discovery

    @property
    def jwk_client(self):
        if self._jwk_client is None:
            from jwt import PyJWKClient

            # Zgodnie z discovery - nie zgadujemy ścieżki, bo nie każdy IdP
            # trzyma JWKS pod /.well-known/jwks.json. Cache jak w CF.
            jwks_uri = self.discovery.get("jwks_uri")
            if not jwks_uri:
                raise RuntimeError(
                    f"Discovery OIDC pod {self.issuer} nie zawiera jwks_uri"
                )
            self._jwk_client = PyJWKClient(
                jwks_uri, cache_keys=True, lifespan=3600,
                headers={"User-Agent": _UA},
            )
        return self._jwk_client

    def authorize_endpoint(self) -> str:
        return self.discovery["authorization_endpoint"]

    def token_endpoint(self) -> str:
        return self.discovery["token_endpoint"]

    def end_session_endpoint(self) -> str | None:
        """Opcjonalne - nie każdy IdP udostępnia single-logout."""
        return self.discovery.get("end_session_endpoint")

    def verify(self, id_token: str, *, nonce: str | None = None) -> dict | None:
        """Zwraca claims, jeśli token jest prawdziwy. W każdym innym wypadku None.

        Zamykamy na głucho: brak tokenu, zły podpis, zły odbiorca, wygaśnięcie,
        niedopasowany nonce - wszystko kończy się odmową, nigdy przepuszczeniem.
        """
        import jwt

        try:
            signing_key = self.jwk_client.get_signing_key_from_jwt(id_token)
            claims = jwt.decode(
                id_token,
                signing_key.key,
                # Pocket ID podpisuje RS256; zostawiamy wąską listę i NIE
                # dopuszczamy HS256 (atakujący mógłby podpisać HS256 kluczem
                # publicznym z JWKS, gdyby biblioteka to przyjęła).
                algorithms=["RS256", "ES256"],
                audience=self.audience,
                issuer=self.issuer,
                options={"require": ["exp", "iat", "aud", "iss", "sub"]},
                # 60 s tolerancji na drift zegara serwer-IdP - inaczej
                # rozjazd o 15 s wywalałby KAŻDE logowanie.
                leeway=60,
            )
        except Exception as e:
            log.warning("Odrzucono ID token OIDC: %s: %s", type(e).__name__, e)
            return None

        # Nonce chroni przed replay-em: wartość wygenerowana w /login/oidc musi
        # wrócić w ID tokenie. Bez tego skradziony token innego logowania byłby
        # akceptowany, dopóki nie wygaśnie.
        if nonce is not None and claims.get("nonce") != nonce:
            log.warning("Niedopasowany nonce w ID tokenie OIDC")
            return None

        if not claims.get("sub"):
            log.warning("ID token OIDC bez stabilnego sub")
            return None
        return claims


def sign_session(payload: dict, secret: str, *, ttl_s: int) -> str:
    """Podpisuje JWT ciasteczka sesji HS256. Osobna funkcja od weryfikatora,
    bo ten klucz jest NASZ - nie IdP."""
    import jwt

    now = int(time.time())
    data = {**payload, "iat": now, "exp": now + ttl_s}
    return jwt.encode(data, secret, algorithm="HS256")


def verify_session(token: str, secret: str) -> dict | None:
    """Odwrotność sign_session. Zwraca None przy czymkolwiek niedobrym."""
    import jwt

    try:
        return jwt.decode(
            token,
            secret,
            algorithms=["HS256"],   # nigdy "none" ani RS256 (klucz jest symetryczny)
            options={"require": ["exp", "iat"]},
        )
    except Exception as e:
        log.info("Odrzucono ciasteczko sesji: %s: %s", type(e).__name__, e)
        return None
