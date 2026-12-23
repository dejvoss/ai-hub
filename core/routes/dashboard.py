"""Pulpit i sonda zdrowia."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from core.artifacts import ArtifactStore
from core.auth import current_user_optional
from core.config import get_settings
from core.db import get_db
from core.links import links_for
from core.models import User
from core.quota import get_entitlement
from core.registry import load_apps
from core.web import ctx_globals, render

settings = get_settings()

router = APIRouter()


@router.get("/", response_class=HTMLResponse)
def dashboard(
    request: Request,
    user: User | None = Depends(current_user_optional),
    db: Session = Depends(get_db),
):
    # Niezalogowany NIE jest odsyłany do logowania - widzi witrynę z katalogiem
    # narzędzi. Strona główna będąca formularzem logowania kosztowała realnych
    # ludzi: na „hasło na request" nie odezwał się nikt, bo nie było widać,
    # po co ma pytać. Uruchomienie dalej wymaga konta.
    if user is None:
        return render(
            request,
            "witryna.html",
            {
                **ctx_globals(request, None, None, "apps"),
                # Wszystkie apki, bez uprawnień: to oferta, nie pulpit.
                "specs": list(load_apps().values()),
                # Dokąd ma prowadzić przycisk „Zaloguj się". Na profilu z
                # Cloudflare Access `/login` jest MARTWE - logowanie
                # deweloperskie za Access byłoby obejściem uwierzytelniania,
                # więc trasa oddaje 401. Kierujemy więc pod ścieżkę chronioną
                # przez Access, a ekran logowania pokaże Cloudflare.
                "logowanie": "/artifacts" if settings.cf_enabled else "/login",
            },
        )

    tiles = []
    for spec in load_apps().values():
        ent = get_entitlement(db, user, spec.slug)
        if ent is None and not user.is_admin:
            continue  # brak uprawnienia = apka w ogóle nie istnieje dla tego usera
        tiles.append({"spec": spec, "ent": ent})

    recent = ArtifactStore(db, user).list(limit=8)
    return render(
        request,
        "dashboard.html",
        {
            **ctx_globals(request, user, db, "apps"),
            "tiles": tiles,
            "links": links_for(user),
            "recent": recent,
        },
    )



@router.get("/healthz")
def healthz():
    return {"status": "ok", "profile": settings.profile, "apps": list(load_apps())}
