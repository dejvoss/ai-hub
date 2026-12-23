"""Formularz apki, uruchomienie zadania i odpytywanie o postęp."""
from __future__ import annotations

import logging
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session
# UWAGA: to musi być UploadFile ze starlette, nie z fastapi.
# request.form() zwraca wersję starlette, a wersja fastapi jest jej podklasą -
# isinstance() z fastapi.UploadFile zwróciłby False i pliki znikałyby po cichu.
from starlette.datastructures import UploadFile

from core.artifacts import ArtifactStore, UploadTooLarge
from core.auth import current_user
from core.config import get_settings
from core.db import get_db
from core.jobs import queue_depth, submit, timeout_watchdog
from core.models import Job, User
from core.quota import NoAccess, QuotaExceeded, check, consume, get_entitlement
from core.registry import apps_accepting, get_app
from core.web import ctx_globals, render

log = logging.getLogger("hub")
settings = get_settings()

router = APIRouter()


@router.get("/apps/{slug}", response_class=HTMLResponse)
def app_form(
    request: Request,
    slug: str,
    from_artifact: str | None = None,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    spec = get_app(slug)
    if spec is None:
        return HTMLResponse("Nie ma takiej apki", status_code=404)

    try:
        ent = check(db, user, slug, spec.cost)
        error = None
    except (NoAccess, QuotaExceeded) as e:
        ent = get_entitlement(db, user, slug)
        error = str(e)

    # przekazanie artefaktu z innej apki - wstępne wypełnienie formularza
    prefill: dict = {}
    source = None
    if from_artifact:
        source = ArtifactStore(db, user).get(from_artifact)
        if source:
            for field in spec.inputs:
                key = field.get("fill_from_artifact")
                if not key:
                    continue
                if key.startswith("meta."):
                    # Nie wszystko, co apka chce podać dalej, jest treścią
                    # artefaktu. Bohater kolorowanki to jedno słowo w metadanych,
                    # a bez tej ścieżki trzeba by go przepisywać z ekranu -
                    # i przy okazji mylić, bo druga apka miała własną wartość
                    # domyślną.
                    prefill[field["name"]] = (source.meta or {}).get(key[5:], "") or ""
                else:
                    prefill[field["name"]] = getattr(source, key, "") or ""

    return render(
        request,
        "app_form.html",
        {
            **ctx_globals(request, user, db, "apps"),
            "spec": spec,
            # opcje rozwijane przy renderowaniu - patrz AppSpec.pola()
            "pola": spec.pola(),
            "ent": ent,
            "error": error,
            "prefill": prefill,
            "source": source,
            # pusta lista = brak wyboru modelu, szablon go wtedy nie pokaże.
            # Katalog bierzemy z providera, którego apka faktycznie używa:
            # transkryptor ma dostać rozmiary Whispera, nie modele Ollamy.
            "models": (settings.models_for(settings.provider_for(spec.uses))
                       if settings.allow_model_choice_for(user.is_admin) else []),
            "default_model": settings.default_model(settings.provider_for(spec.uses)),
        },
    )


@router.post("/apps/{slug}/run", response_class=HTMLResponse)
async def app_run(
    request: Request,
    slug: str,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    spec = get_app(slug)
    if spec is None or spec.run is None:
        return HTMLResponse("Nie ma takiej apki", status_code=404)

    # 1. limit sprawdzany PRZED robotą
    try:
        check(db, user, slug, spec.cost)
    except (NoAccess, QuotaExceeded) as e:
        return render(
            request, "partials/error.html", {"message": str(e)}, status_code=403
        )

    # 2. zebranie wejścia zgodnie z manifestem
    form = await request.form()
    store = ArtifactStore(db, user)
    inputs: dict = {}
    for field in spec.inputs:
        name = field["name"]
        value = form.get(name)
        if field.get("type") == "file":
            if isinstance(value, UploadFile) and value.filename:
                try:
                    inputs[name] = store.store_upload(value.filename, value.file)
                except UploadTooLarge as e:
                    return render(
                        request, "partials/error.html", {"message": str(e)}, status_code=413
                    )
                inputs["_filename"] = value.filename
            elif field.get("required"):
                return render(
                    request,
                    "partials/error.html",
                    {"message": f"Brakuje pliku: {field['label']}"},
                    status_code=400,
                )
        elif field.get("type") == "multiselect":
            # Wiele wartości pod jedną nazwą - `form.get()` zwróciłby ostatnią.
            # Sklejamy przecinkiem, żeby wejście zadania zostało tekstem: taki
            # zapis mieści się w JSON-ie kolumny `jobs.inputs` bez wyjątków.
            inputs[name] = ",".join(form.getlist(name))
        else:
            inputs[name] = value

    parent_id = form.get("parent_id") or None

    # Wybór modelu pochodzi z formularza, więc jest daną od użytkownika:
    # honorujemy go tylko wtedy, gdy profil na to pozwala i model jest w katalogu.
    model = form.get("_model") or None
    provider = settings.provider_for(spec.uses)
    # Ta sama reguła co przy renderowaniu formularza. Sprawdzana JESZCZE RAZ,
    # bo pole formularza to dane od użytkownika - brak pola w HTML-u nikomu
    # nie przeszkadza dopisać go do żądania.
    if model and not (settings.allow_model_choice_for(user.is_admin)
                      and settings.model_allowed(model, provider)):
        model = None

    # 3. pobranie limitu i utworzenie zadania w jednej transakcji
    try:
        consume(db, user, slug, spec.cost)
    except (NoAccess, QuotaExceeded) as e:
        # ktoś zdążył zużyć ostatnią próbę między sprawdzeniem a pobraniem
        return render(
            request, "partials/error.html", {"message": str(e)}, status_code=403
        )
    job = Job(user_id=user.id, app_slug=slug, status="pending", inputs={
        k: v for k, v in inputs.items() if isinstance(v, (str, int, float, type(None)))
    })
    db.add(job)
    db.commit()

    submit(job.id, user.id, slug, inputs, parent_id, model)

    return render(request, "partials/job.html", {"request": request, "job": job, "spec": spec})


@router.get("/jobs/{job_id}", response_class=HTMLResponse)
def job_status(
    request: Request,
    job_id: str,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    """HTMX odpytuje ten adres co sekundę, dopóki zadanie trwa.

    Przy okazji sprzątamy zadania po terminie - nie trzeba osobnego demona,
    bo i tak ktoś odpytuje właśnie wtedy, gdy coś jest w toku.
    """
    timeout_watchdog()

    job = db.get(Job, job_id)
    if job is None or job.user_id != user.id:
        return HTMLResponse("Nie znaleziono", status_code=404)
    db.refresh(job)  # postęp zapisuje inny wątek

    spec = get_app(job.app_slug)
    artifact = ArtifactStore(db, user).get(job.artifact_id) if job.artifact_id else None

    # Od UTWORZENIA, nie od startu. Liczone od `started_at`, licznik cofał się
    # do zera w chwili, gdy zadanie ruszało z kolejki - a przy dwóch workerach
    # i długiej transkrypcji czekanie potrafi trwać minuty. Z ekranu wyglądało
    # to jak „doszło do 190 sekund i zaczyna od nowa".
    start = job.created_at
    elapsed = 0
    if start:
        if start.tzinfo is None:
            start = start.replace(tzinfo=timezone.utc)
        end = job.finished_at or datetime.now(timezone.utc)
        if end.tzinfo is None:
            end = end.replace(tzinfo=timezone.utc)
        elapsed = max(0, int((end - start).total_seconds()))

    return render(
        request,
        "partials/job.html",
        {
            "request": request,
            "job": job,
            "spec": spec,
            "artifact": artifact,
            "elapsed": elapsed,
            "queued": queue_depth(),
            "targets": apps_accepting(artifact.type) if artifact else [],
        },
    )

