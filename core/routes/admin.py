"""Panel administratora - nadawanie dostępu i limitów."""
from __future__ import annotations

import re

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from core.auth import current_user, get_or_create_user
from core.db import get_db
from core.leaderboard import zadania
from core.logs import bufor
from core import zrodla
from core.models import User
from core.quota import get_entitlement, grant, revoke
from core.registry import load_apps
from core.web import ctx_globals, render

router = APIRouter()


@router.get("/admin", response_class=HTMLResponse)
def admin(request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if not user.is_admin:
        return HTMLResponse("Tylko administrator", status_code=403)
    users = db.query(User).order_by(User.created_at.desc()).all()
    return render(
        request,
        "admin.html",
        {**ctx_globals(request, user, db, "admin"), "users": users, "specs": list(load_apps().values()),
         "get_entitlement": get_entitlement, "db": db,
         "zrodla": zrodla.presety(), "wbudowane": set(zrodla.stale()),
         "z_configu": set(zrodla.z_configu()),
         "do_configu": zrodla.jako_yaml_do_configu(),
         "plik_zrodel": zrodla.KATALOG.plik},
    )


@router.post("/admin/grant")
def admin_grant(
    email: str = Form(...),
    app_slug: str = Form(...),
    quota: int = Form(5),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    if not user.is_admin:
        return HTMLResponse("Tylko administrator", status_code=403)
    target = get_or_create_user(db, email)
    grant(db, target, app_slug, quota)
    return RedirectResponse("/admin", status_code=302)


@router.post("/admin/zapros")
def admin_zapros(
    email: str = Form(...),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    """Pre-utworzenie konta po mailu, przed pierwszym logowaniem.

    Potrzebne, bo dzisiaj wiersz w `users` rodzi się dopiero przy pierwszym
    `identify()`. W trybie OIDC znaczy to: admin musi czekać, aż nowy człowiek
    zaloguje się przez Pocket ID, zanim będzie mógł nadać mu uprawnienia -
    co jest kurą zasiadającą na jajku, bo bez entitlementów nowy user widzi
    hub bez żadnej apki.

    Konto bez `sub` dostaje go przy pierwszym OIDC callbacku (patrz
    `get_or_create_user`: dopasowanie po mailu, gdy po sub nie ma).
    """
    if not user.is_admin:
        return HTMLResponse("Tylko administrator", status_code=403)
    get_or_create_user(db, email.strip())
    return RedirectResponse("/admin", status_code=302)


@router.post("/admin/revoke")
def admin_revoke(
    email: str = Form(...),
    app_slug: str = Form(...),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    """Zdjęcie entitlementu - apka znika z pulpitu tego użytkownika."""
    if not user.is_admin:
        return HTMLResponse("Tylko administrator", status_code=403)
    target = db.query(User).filter(User.email == email.strip().lower()).one_or_none()
    if target is None:
        return HTMLResponse("Nie ma takiego użytkownika", status_code=404)
    revoke(db, target, app_slug)
    return RedirectResponse("/admin", status_code=302)


@router.post("/admin/reset")
def admin_reset(
    email: str = Form(...),
    app_slug: str = Form(...),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    """Zerowanie licznika quota_used. Kwota pozostaje, licznik startuje od zera."""
    if not user.is_admin:
        return HTMLResponse("Tylko administrator", status_code=403)
    target = db.query(User).filter(User.email == email.strip().lower()).one_or_none()
    if target is None:
        return HTMLResponse("Nie ma takiego użytkownika", status_code=404)
    ent = get_entitlement(db, target, app_slug)
    if ent is not None:
        ent.quota_used = 0
        db.commit()
    return RedirectResponse("/admin", status_code=302)


@router.get("/admin/leaderboard", response_class=HTMLResponse)
def admin_leaderboard(
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    """Wyniki pomiarów modeli. TYLKO dla administratora.

    Sam pomiar robi `scripts/leaderboard.py` - świadomie, bo trwa minuty
    i kosztuje. Tutaj jest wyłącznie odczyt. Dla admina, bo mówi, jakie modele
    stoją w tej instancji i jak sobie radzą; klientowi do niczego.
    """
    if not user.is_admin:
        return HTMLResponse("Tylko administrator", status_code=403)

    return render(
        request,
        "admin_leaderboard.html",
        {**ctx_globals(request, user, db, "admin"), "zadania": zadania()},
    )


@router.get("/admin/logs", response_class=HTMLResponse)
def admin_logs(
    request: Request,
    poziom: str = "",
    szukaj: str = "",
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    """Ostatnie logi procesu. TYLKO dla administratora.

    Tu widać to, czego użytkownik nie zobaczy nigdy: pełne tracebacki i każde
    wyjście na zewnątrz (httpx loguje adres i czas). To jest różnica między
    "nie udało się połączyć" a "nie udało się połączyć z host.docker.internal
    :11434, po 300 sekundach".
    """
    if not user.is_admin:
        # Ten sam kształt odmowy co reszta panelu - log potrafi zawierać
        # adresy usług wewnętrznych, więc nie ma prawa wyjść poza admina.
        return HTMLResponse("Tylko administrator", status_code=403)

    return render(
        request,
        "admin_logs.html",
        {
            **ctx_globals(request, user, db, "admin"),
            "wpisy": bufor().wpisy(poziom=poziom, szukaj=szukaj),
            "poziom": poziom,
            "szukaj": szukaj,
        },
    )


@router.post("/admin/zrodla/dodaj")
def admin_zrodla_dodaj(
    nazwa: str = Form(...),
    etykieta: str = Form(""),
    opis: str = Form(""),
    domeny: str = Form(...),
    user: User = Depends(current_user),
):
    """Ręczne dopisanie źródła do katalogu. TYLKO administrator.

    Katalog steruje każdym kolejnym wyszukiwaniem w hubie, więc zmiana tutaj
    dotyka wszystkich użytkowników instancji - to jest konfiguracja, nie
    prywatna notatka. Wyszukiwarka źródeł dopisuje automatycznie, ale ona
    przynajmniej sprawdza kandydata próbnym wyszukiwaniem; wpis z ręki nie
    przechodzi żadnej weryfikacji, więc zostaje przy administratorze.
    """
    if not user.is_admin:
        return HTMLResponse("Tylko administrator", status_code=403)

    # Domeny rozdzielone przecinkiem, spacją albo nową linią - człowiek wkleja
    # je z różnych miejsc i nie ma powodu, żeby musiał pamiętać, którym znakiem.
    lista = [d.strip() for d in re.split(r"[,\s]+", domeny) if d.strip()]
    try:
        zrodla.dodaj(nazwa.strip().lower(), etykieta=etykieta.strip(),
                     opis=opis.strip(), domeny_=lista,
                     przez=user.email, powod="dopisane ręcznie w panelu")
    except ValueError as e:
        return HTMLResponse(f"Nie dodano: {e}", status_code=400)
    return RedirectResponse("/admin", status_code=302)


@router.post("/admin/zrodla/usun")
def admin_zrodla_usun(
    nazwa: str = Form(...),
    user: User = Depends(current_user),
):
    """Usunięcie źródła dopisanego. Wbudowanego nie da się skasować."""
    if not user.is_admin:
        return HTMLResponse("Tylko administrator", status_code=403)
    zrodla.usun(nazwa)
    return RedirectResponse("/admin", status_code=302)
