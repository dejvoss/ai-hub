"""Limity. Jedno miejsce w całym systemie.

To jest dokładnie ten kod, który przy osobnych kontenerach musiałbyś
albo powielić, albo wystawić jako kolejny serwis sieciowy.
"""
from __future__ import annotations

from sqlalchemy import update
from sqlalchemy.orm import Session

from core.config import get_settings
from core.models import Entitlement, User


class QuotaExceeded(Exception):
    pass


class NoAccess(Exception):
    pass


def get_entitlement(db: Session, user: User, app_slug: str) -> Entitlement | None:
    return (
        db.query(Entitlement)
        .filter(Entitlement.user_id == user.id, Entitlement.app_slug == app_slug)
        .one_or_none()
    )


def grant(db: Session, user: User, app_slug: str, quota: int | None = None) -> Entitlement:
    """Nadaj dostęp do apki. To jest cała 'instalacja apki dla klienta'."""
    ent = get_entitlement(db, user, app_slug)
    if ent is None:
        ent = Entitlement(
            user_id=user.id,
            app_slug=app_slug,
            quota_total=quota if quota is not None else get_settings().default_quota,
        )
        db.add(ent)
    elif quota is not None:
        ent.quota_total = quota
    db.commit()
    return ent


def revoke(db: Session, user: User, app_slug: str) -> None:
    ent = get_entitlement(db, user, app_slug)
    if ent:
        db.delete(ent)
        db.commit()


def check(db: Session, user: User, app_slug: str, cost: int = 1) -> Entitlement:
    """Sprawdzenie PRZED uruchomieniem - żeby user zobaczył sensowny komunikat,
    a nie błąd 429 z API providera w połowie roboty."""
    if user.is_admin:
        return get_entitlement(db, user, app_slug) or Entitlement(
            user_id=user.id, app_slug=app_slug, quota_total=10**6, quota_used=0
        )
    ent = get_entitlement(db, user, app_slug)
    if ent is None:
        raise NoAccess(f"Brak dostępu do apki '{app_slug}'")
    if ent.remaining < cost:
        raise QuotaExceeded(
            f"Limit wyczerpany: wykorzystano {ent.quota_used} z {ent.quota_total}"
        )
    return ent


def consume(db: Session, user: User, app_slug: str, cost: int = 1) -> None:
    """Pobranie limitu - jednym warunkowym UPDATE, nie odczytem i zapisem.

    Sprawdzenie i odjęcie muszą być jedną operacją. Rozdzielone, przepuszczają
    dwa równoległe kliknięcia: oba czytają "zostały 2", oba odejmują, licznik
    schodzi poniżej zera. Baza rozstrzyga to sama - jeśli warunek nie jest
    spełniony, żaden wiersz nie zostaje zmieniony i wiemy, że limit się skończył.
    """
    if user.is_admin:
        return

    ent = check(db, user, app_slug, cost)  # rozróżnia brak dostępu od braku limitu

    result = db.execute(
        update(Entitlement)
        .where(
            Entitlement.id == ent.id,
            Entitlement.quota_used + cost <= Entitlement.quota_total,
        )
        .values(quota_used=Entitlement.quota_used + cost)
    )
    db.commit()

    if result.rowcount == 0:
        # ktoś inny zdążył pierwszy między check() a tym UPDATE
        db.refresh(ent)
        raise QuotaExceeded(
            f"Limit wyczerpany: wykorzystano {ent.quota_used} z {ent.quota_total}"
        )
    db.refresh(ent)


def refund(db: Session, user: User, app_slug: str, cost: int = 1) -> None:
    """Zadanie padło z winy systemu - oddajemy próbę."""
    if user.is_admin:
        return
    ent = get_entitlement(db, user, app_slug)
    if ent:
        ent.quota_used = max(0, ent.quota_used - cost)
        db.commit()
