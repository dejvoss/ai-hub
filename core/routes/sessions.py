"""Trasy apek sesyjnych: rozmowa zamiast formularza.

Dlaczego to NIE idzie przez kolejkę zadań, choć wygląda podobnie: kolejka
istnieje po to, żeby długa robota bez nadzoru przeżyła restart i pokazywała
postęp. Tura rozmowy nie potrzebuje ani jednego, ani drugiego - człowiek
siedzi i czeka na odpowiedź. Krok liczy się więc SYNCHRONICZNIE w żądaniu;
FastAPI odpala funkcje `def` w puli wątków, więc wolna tura nie blokuje
pętli zdarzeń.

Hub widzi tylko trzy funkcje apki - `start`, `step`, `finish`. Cała złożoność
agentów i ich pamięci zostaje w środku apki; to jest ta sama granica, co
`run(ctx, inputs)` przy zadaniach.
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from core.artifacts import ArtifactStore
from core.auth import current_user
from core.context import AppContext
from core.db import get_db
from core.jobs import _friendly_error
from core.models import AppSession, User
from core.quota import NoAccess, QuotaExceeded, check, consume, refund
from core.registry import get_app
from core.web import ctx_globals, render

log = logging.getLogger(__name__)
router = APIRouter()

# Twardy sufit na rozmowę. Apka powinna kończyć sama (`done`), ale limit
# rozliczamy per SESJA, nie per turę - bez sufitu jedna sesja mogłaby mielić
# tokeny bez końca. To zabezpieczenie huba, nie element projektu apki.
MAKS_TUR = int(__import__("os").getenv("HUB_MAX_TUR", "60"))


def _sesja(db: Session, user: User, sesja_id: str) -> AppSession | None:
    """Sesja TEGO użytkownika albo nic. Ta sama zasada co przy artefaktach:
    filtr po `user_id` siedzi w jednym miejscu i nie wolno go omijać."""
    return (
        db.query(AppSession)
        .filter(AppSession.id == sesja_id, AppSession.user_id == user.id)
        .first()
    )


def _dopisz(sesja: AppSession, kto: str, tekst: str) -> None:
    """SQLAlchemy nie zauważy zmiany w miejscu na kolumnie JSON - podmieniamy
    całą listę, inaczej wypowiedź ginie po commicie."""
    sesja.transcript = list(sesja.transcript or []) + [{"kto": kto, "tekst": tekst}]


@router.post("/apps/{slug}/sesja", response_class=HTMLResponse)
async def sesja_start(
    request: Request,
    slug: str,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    spec = get_app(slug)
    if spec is None or spec.start is None:
        return HTMLResponse("Nie ma takiej apki", status_code=404)

    try:
        check(db, user, slug, spec.cost)
    except (NoAccess, QuotaExceeded) as e:
        return render(request, "partials/error.html", {"message": str(e)}, status_code=403)

    form = await request.form()
    config = {k: v for k, v in form.items() if isinstance(v, str) and k != "_model"}

    sesja = AppSession(user_id=user.id, app_slug=slug, status="active", state={}, transcript=[])
    db.add(sesja)
    db.commit()

    ctx = AppContext.build(db, user, model=form.get("_model") or None, uses=spec.uses)
    try:
        wynik = spec.start(ctx, config)
    except Exception as e:
        log.exception("Nie udało się zacząć sesji %s (%s)", sesja.id, slug)
        db.delete(sesja)
        db.commit()
        return render(request, "partials/error.html",
                      {"message": _friendly_error(e)}, status_code=500)

    # Limit pobieramy DOPIERO gdy rozmowa faktycznie ruszyła. Nieudany start
    # nie ma prawa zjeść sesji z licznika.
    try:
        consume(db, user, slug, spec.cost)
    except (NoAccess, QuotaExceeded) as e:
        db.delete(sesja)
        db.commit()
        return render(request, "partials/error.html", {"message": str(e)}, status_code=403)

    sesja.state = wynik.get("state") or {}
    _dopisz(sesja, "agent", wynik.get("message", ""))
    db.commit()

    # HTMX podmieniłby całą stronę w `#result`, więc przy żądaniu z HTMX
    # prosimy przeglądarkę o normalne przejście. Bez HTMX (testy, curl)
    # zwykłe przekierowanie.
    if request.headers.get("hx-request"):
        odp = HTMLResponse("", status_code=200)
        odp.headers["HX-Redirect"] = f"/sesje/{sesja.id}"
        return odp
    return RedirectResponse(f"/sesje/{sesja.id}", status_code=303)


@router.get("/sesje/{sesja_id}", response_class=HTMLResponse)
def sesja_widok(
    request: Request,
    sesja_id: str,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    sesja = _sesja(db, user, sesja_id)
    if sesja is None:
        return HTMLResponse("Nie znaleziono", status_code=404)

    spec = get_app(sesja.app_slug)
    artefakt = None
    if sesja.state.get("_artefakt"):
        artefakt = ArtifactStore(db, user).get(sesja.state["_artefakt"])

    return render(request, "sesja.html", {
        **ctx_globals(request, user, db, "apps"),
        "sesja": sesja,
        "spec": spec,
        "artifact": artefakt,
        "maks_tur": MAKS_TUR,
    })


@router.post("/sesje/{sesja_id}/krok", response_class=HTMLResponse)
async def sesja_krok(
    request: Request,
    sesja_id: str,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    sesja = _sesja(db, user, sesja_id)
    if sesja is None:
        return HTMLResponse("Nie znaleziono", status_code=404)
    spec = get_app(sesja.app_slug)
    if spec is None or spec.step is None:
        return HTMLResponse("Nie ma takiej apki", status_code=404)

    form = await request.form()
    wejscie = (form.get("wejscie") or "").strip()

    if sesja.status != "active":
        return _rozmowa(request, user, db, sesja, spec, "Ta rozmowa jest już zamknięta.")
    if not wejscie:
        return _rozmowa(request, user, db, sesja, spec)
    if sesja.turns >= MAKS_TUR:
        sesja.status = "finished"
        db.commit()
        return _rozmowa(request, user, db, sesja, spec,
                        f"Rozmowa osiągnęła limit {MAKS_TUR} tur i została zamknięta.")

    _dopisz(sesja, "user", wejscie)
    sesja.turns += 1
    db.commit()

    ctx = AppContext.build(db, user, uses=spec.uses)
    try:
        wynik = spec.step(ctx, dict(sesja.state or {}), wejscie)
    except Exception as e:
        # Błąd jednej tury nie zamyka rozmowy - poprzednie wypowiedzi zostają
        # i da się spróbować jeszcze raz innym zdaniem.
        log.exception("Tura sesji %s (%s) nie powiodła się", sesja.id, sesja.app_slug)
        db.commit()
        return _rozmowa(request, user, db, sesja, spec, _friendly_error(e))

    sesja.state = wynik.get("state") or sesja.state
    _dopisz(sesja, "agent", wynik.get("message", ""))
    db.commit()

    if wynik.get("done"):
        return _zakoncz(request, user, db, sesja, spec)
    return _rozmowa(request, user, db, sesja, spec)


@router.post("/sesje/{sesja_id}/koniec", response_class=HTMLResponse)
def sesja_koniec(
    request: Request,
    sesja_id: str,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    sesja = _sesja(db, user, sesja_id)
    if sesja is None:
        return HTMLResponse("Nie znaleziono", status_code=404)
    spec = get_app(sesja.app_slug)
    if spec is None:
        return HTMLResponse("Nie ma takiej apki", status_code=404)
    return _zakoncz(request, user, db, sesja, spec)


def _zakoncz(request, user, db, sesja, spec):
    """Domknięcie rozmowy: wynik apki zapisujemy jak każdy inny artefakt."""
    if sesja.status != "active" or spec.finish is None:
        return _rozmowa(request, user, db, sesja, spec)

    ctx = AppContext.build(db, user, uses=spec.uses)
    try:
        wynik = spec.finish(ctx, dict(sesja.state or {}))
    except Exception as e:
        log.exception("Zamknięcie sesji %s nie powiodło się", sesja.id)
        return _rozmowa(request, user, db, sesja, spec, _friendly_error(e))

    art = ArtifactStore(db, user).save(
        app_slug=sesja.app_slug,
        type=wynik.get("type", spec.produces or "text"),
        title=wynik.get("title", spec.name),
        content=wynik.get("content"),
        path=wynik.get("path"),
        meta={**wynik.get("meta", {}), "tur": sesja.turns},
    )
    sesja.state = {**(sesja.state or {}), "_artefakt": art.id}
    sesja.status = "finished"
    db.commit()
    return _rozmowa(request, user, db, sesja, spec)


def _rozmowa(request, user, db, sesja, spec, blad: str = ""):
    artefakt = None
    if (sesja.state or {}).get("_artefakt"):
        artefakt = ArtifactStore(db, user).get(sesja.state["_artefakt"])
    return render(request, "partials/rozmowa.html", {
        "request": request,
        "sesja": sesja,
        "spec": spec,
        "artifact": artefakt,
        "blad": blad,
        "maks_tur": MAKS_TUR,
    })
