"""Rusztowanie widoków: szablony i dane wspólne dla każdej strony.

Osobno od main.py, bo potrzebuje tego każdy moduł tras, a import z main.py
robiłby cykl (main importuje trasy, trasy importowałyby main).
"""
from __future__ import annotations

from fastapi import Request
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from core.config import BASE_DIR, get_settings
from core.links import links_for
from core.markdown import do_html
from core.models import User
from core.quota import get_entitlement
from core.artifacts import MAX_UPLOAD_BYTES
from core.registry import load_apps

settings = get_settings()
templates = Jinja2Templates(directory=str(BASE_DIR / "core" / "templates"))
# Wynik apki bywa markdownem (raport badawczy, SEO, Shorty). Filtr zamienia go
# na HTML, uciekając wcześniej wszystko, co przyszło z zewnątrz - patrz
# core/markdown.py. Szablon woła `{{ tekst|markdown }}`.
templates.env.filters["markdown"] = do_html


def render(request: Request, name: str, ctx: dict | None = None, status_code: int = 200):
    return templates.TemplateResponse(request, name, ctx or {}, status_code=status_code)


def ctx_globals(
    request: Request,
    user: User | None,
    db: Session | None = None,
    active: str = "",
) -> dict:
    """Wspólne dane dla każdego widoku: kto, jaki profil, ile usług w topbarze."""
    count = 0
    if user is not None and db is not None:
        visible_apps = sum(
            1
            for spec in load_apps().values()
            if user.is_admin or get_entitlement(db, user, spec.slug) is not None
        )
        count = visible_apps + len(links_for(user))
    return {
        "request": request,
        "user": user,
        "profile": settings.profile,
        "active": active,
        "service_count": count,
        # Limit uploadu w szablonie, żeby formularz mógł go napisać przy polu
        # i sprawdzić w przeglądarce PRZED wysłaniem. Wysyłka 500 MB przez
        # Tailscale trwa minuty; dowiadywanie się po nich, że plik jest za duży,
        # to najgorszy możliwy moment.
        "max_upload_mb": MAX_UPLOAD_BYTES // 1024 // 1024,
    }

