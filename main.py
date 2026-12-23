"""AI Hub - jedna aplikacja, wiele apek.

Ten plik tylko składa całość: aplikacja, middleware, start i podpięcie tras.
Same trasy siedzą w core/routes/ - po jednym module na obszar. Rozbicie
przyszło wtedy, gdy jeden plik przekroczył 400 linii; wcześniej trzymanie
routingu w kupie było łatwiejsze do ogarnięcia niż skakanie po plikach.
"""
from __future__ import annotations

import logging

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from core.auth import warn_about_configuration
from core.config import BASE_DIR, DATA_DIR, get_settings
from core.db import init_db
from core.jobs import recover_stale_jobs
from core.logs import podepnij as podepnij_bufor_logow
from core.providers import opis_providerow
from core.registry import load_apps
from urllib.parse import quote

from fastapi.exception_handlers import http_exception_handler
from fastapi.responses import RedirectResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from core.routes import admin, apps, artifacts, auth, dashboard, sessions

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
# Bufor podpinamy PRZED czymkolwiek innym, żeby złapać też błędy ze startu -
# to one są najtrudniejsze do zobaczenia, gdy hub stoi w kontenerze.
podepnij_bufor_logow()
log = logging.getLogger("hub")

settings = get_settings()
app = FastAPI(title="AI Hub")
app.add_middleware(SessionMiddleware, secret_key=settings.secret_key)
app.mount("/static", StaticFiles(directory=BASE_DIR / "core" / "static"), name="static")

# Baza i apki wstają przy imporcie, nie w evencie startowym - dzięki temu
# działa tak samo pod uvicornem, w testach i w notebooku.
init_db()
_specs = load_apps()
log.info("Profil: %s | %s", settings.profile, opis_providerow())
log.info("Apki: %s", ", ".join(_specs) or "brak")
# Gdzie leżą dane, mówimy wprost: katalog idzie za HUB_DATA_DIR, nie za
# profilem. Kontener trzyma je w wolumenie, ./start.sh w ./data - czyli na
# jednej maszynie bywają DWA komplety, z osobnymi bazami i osobnym katalogiem
# źródeł. Bez tej linii wygląda to, jakby hub gubił dane przy zmianie profilu.
log.info("Dane: %s", DATA_DIR)
warn_about_configuration()
# po restarcie zadania w locie są martwe - zamykamy je i oddajemy próby
recover_stale_jobs()

# Kolejność ma znaczenie tylko tam, gdzie ścieżki mogłyby się przykryć -
# tutaj nie mogą, więc jest po prostu czytelna.
@app.exception_handler(StarletteHTTPException)
async def brak_logowania(request: Request, exc: StarletteHTTPException):
    """401 dla przeglądarki to przekierowanie na logowanie, dla API zostaje 401.

    Na witrynie człowiek klika kafelek narzędzia i trafia na trasę wymagającą
    konta. Nagi komunikat „401 Wymagane logowanie" kończył wizytę - a chodzi
    o to, żeby zaprowadził do logowania i wrócił tam, gdzie klikał.

    Rozróżniamy po tym, CZYM ktoś pyta, a nie po trasie: żądanie GET, które
    przyjmuje HTML i nie jest żądaniem HTMX, to przeglądarka. Wszystko inne -
    HTMX, curl, klient API - dostaje 401 jak dotąd, bo przekierowanie na
    stronę logowania byłoby dla nich bezużyteczną odpowiedzią 200.

    Dokąd kieruje 303 zależy od trybu:
      - OIDC → /login/oidc (Pocket ID),
      - CF Access albo dev-login → /login (strona z informacją lub formularz).
    /login i tak sam redirectuje do /login/oidc, gdy OIDC jest aktywny, więc
    ten warunek jest tu tylko po to, żeby w okresie przejściowym nie było
    pośredniego skoku i nie mignęła strona „Dostęp przez tunel".
    """
    if exc.status_code == 401 and request.method == "GET" \
            and "text/html" in request.headers.get("accept", "") \
            and not request.headers.get("hx-request"):
        cel = request.url.path
        if request.url.query:
            cel = f"{cel}?{request.url.query}"
        start_logowania = "/login/oidc" if settings.oidc_enabled else "/login"
        return RedirectResponse(
            f"{start_logowania}?next={quote(cel, safe='')}", status_code=302,
        )
    return await http_exception_handler(request, exc)


app.include_router(auth.router)
app.include_router(dashboard.router)
app.include_router(apps.router)
app.include_router(sessions.router)
app.include_router(artifacts.router)
app.include_router(admin.router)
