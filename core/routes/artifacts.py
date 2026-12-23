"""Lista wyników, podgląd i pobieranie tych, które są plikami."""
from __future__ import annotations

import logging
import re
from pathlib import Path

from fastapi import APIRouter, Depends, Request
from fastapi.responses import FileResponse, HTMLResponse
from sqlalchemy.orm import Session

from core.artifacts import ArtifactStore
from core.auth import current_user
from core.config import FILES_DIR
from core.db import get_db
from core.models import User
from core.registry import apps_accepting
from core.web import ctx_globals, render

log = logging.getLogger("hub")

router = APIRouter()


@router.get("/artifacts", response_class=HTMLResponse)
def artifacts_list(
    request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)
):
    items = ArtifactStore(db, user).list(limit=100)
    return render(
        request,
        "artifacts.html",
        {**ctx_globals(request, user, db, "artifacts"), "items": items},
    )


@router.get("/artifacts/{artifact_id}", response_class=HTMLResponse)
def artifact_detail(
    request: Request,
    artifact_id: str,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    store = ArtifactStore(db, user)
    art = store.get(artifact_id)
    if art is None:
        return HTMLResponse("Nie znaleziono", status_code=404)

    # hub sam wie, do których apek można to podać - po typie artefaktu
    targets = [a for a in apps_accepting(art.type) if a.slug != art.app_slug]
    parent = store.get(art.parent_id) if art.parent_id else None
    return render(
        request,
        "artifact.html",
        {
            **ctx_globals(request, user, db),
            "art": art,
            "targets": targets,
            "parent": parent,
        },
    )


@router.get("/artifacts/{artifact_id}/tresc", response_class=HTMLResponse)
def artifact_tresc(
    request: Request,
    artifact_id: str,
    widok: str = "html",
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    """Sam fragment z treścią - HTMX podmienia nim to, co jest na stronie.

    Osobna trasa zamiast parametru na stronie artefaktu, bo ten sam przełącznik
    działa też na ekranie tuż po uruchomieniu zadania, gdzie nie ma dokąd
    przeładować strony.
    """
    art = ArtifactStore(db, user).get(artifact_id)
    if art is None:
        return HTMLResponse("Nie znaleziono", status_code=404)
    return render(request, "partials/tresc.html", {"request": request, "art": art,
                                                   "widok": widok})


@router.get("/artifacts/{artifact_id}/download")
def artifact_download(
    artifact_id: str,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    """Pobranie wyniku, który jest plikiem - PDF kolorowanki, napisy .srt.

    Dwa warunki, oba muszą być spełnione. ArtifactStore.get() filtruje po
    użytkowniku, więc podmiana id w adresie nie pokaże cudzego pliku. Ścieżka
    musi dodatkowo leżeć w FILES_DIR: gdyby kiedyś jakaś apka zapisała do
    `path` cokolwiek innego, ta trasa i tak nie wyda pliku spoza magazynu.
    """
    art = ArtifactStore(db, user).get(artifact_id)
    if art is None or not art.path:
        return HTMLResponse("Nie znaleziono", status_code=404)

    path = Path(art.path).resolve()
    if not path.is_file() or FILES_DIR.resolve() not in path.parents:
        log.warning("Artefakt %s wskazuje na plik spoza magazynu: %s", art.id, art.path)
        return HTMLResponse("Nie znaleziono", status_code=404)

    return FileResponse(
        path,
        filename=f"{_safe_filename(art.title)}{path.suffix}",
        media_type="application/octet-stream",
    )


def _safe_filename(title: str) -> str:
    """Nazwa do pobrania robiona z tytułu artefaktu, więc z danych od modelu.

    Zostawiamy tylko znaki, które nie mogą wyjść poza katalog ani rozbić
    nagłówka Content-Disposition.
    """
    # Tytułem bywa nazwa wgranego pliku ("szkolenie.wav"), a rozszerzenie
    # dokładamy niżej z pliku wynikowego - inaczej wychodzi "szkoleniewav.srt".
    clean = re.sub(r"[^\w\s-]", "", Path(title or "").stem, flags=re.UNICODE).strip()
    clean = re.sub(r"[\s]+", "-", clean)
    return clean[:60] or "wynik"

