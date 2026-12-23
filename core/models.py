"""Modele bazy. Pięć tabel obsługuje wszystkie apki - obecne i przyszłe.

Uwaga na 'artifacts': to jest serce przenoszenia danych między apkami.
Apka nigdy nie dostaje treści od innej apki - dostaje id artefaktu.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def _uuid() -> str:
    return uuid.uuid4().hex


def _now() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    # Stabilny identyfikator z dostawcy OIDC (`sub` z ID tokena Pocket ID).
    # Email bywa zmienny, `sub` nie - tylko on jednoznacznie łączy dwa logowania
    # tego samego człowieka. Pusty do czasu pierwszego OIDC login-u; admin
    # może pre-utworzyć konto po mailu, a sub dopnie się przy pierwszym
    # callbacku. UNIQUE, ale NULLABLE - stare konta (sprzed OIDC) go nie mają.
    sub: Mapped[str | None] = mapped_column(String(255), unique=True, nullable=True, index=True)
    org: Mapped[str | None] = mapped_column(String(255), nullable=True)
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)

    entitlements: Mapped[list["Entitlement"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )


class Entitlement(Base):
    """Kto ma dostęp do której apki i ile mu zostało.

    Brak wiersza = brak dostępu. Apka w ogóle nie pojawi się na dashboardzie.
    To jest odpowiedź na 'biuro księgowe nie potrzebuje kolorowanek'.
    """

    __tablename__ = "entitlements"
    __table_args__ = (UniqueConstraint("user_id", "app_slug"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    app_slug: Mapped[str] = mapped_column(String(64), index=True)
    quota_total: Mapped[int] = mapped_column(Integer, default=5)
    quota_used: Mapped[int] = mapped_column(Integer, default=0)

    user: Mapped[User] = relationship(back_populates="entitlements")

    @property
    def remaining(self) -> int:
        return max(0, self.quota_total - self.quota_used)


class Artifact(Base):
    """Wynik dowolnej apki. Wspólny format = darmowe przekazywanie między apkami."""

    __tablename__ = "artifacts"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    app_slug: Mapped[str] = mapped_column(String(64))
    type: Mapped[str] = mapped_column(String(32), index=True)  # audio|transcript|text|image
    title: Mapped[str] = mapped_column(String(255), default="")
    content: Mapped[str | None] = mapped_column(Text, nullable=True)  # treść tekstowa
    path: Mapped[str | None] = mapped_column(String(512), nullable=True)  # plik na dysku
    meta: Mapped[dict] = mapped_column(JSON, default=dict)
    parent_id: Mapped[str | None] = mapped_column(
        ForeignKey("artifacts.id"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now, index=True)


class Job(Base):
    """Uruchomienie apki typu 'task'. Trzyma status dla długich zadań."""

    __tablename__ = "jobs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    app_slug: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16), default="pending")  # pending|running|done|error
    inputs: Mapped[dict] = mapped_column(JSON, default=dict)
    artifact_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    # Kto to zadanie wykonuje i kiedy ostatnio dał znak życia.
    # Bez tego jedyną informacją o "martwym" zadaniu jest jego wiek, a wiek nie
    # odróżnia zadania po restarcie od zadania, które właśnie trwa w innym
    # procesie. Przy jednym procesie to bez znaczenia; przy `uvicorn --workers N`
    # decyduje o tym, czy proces B nie zabije zadań procesu A.
    owner: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    # postęp raportowany przez apkę - to, co w Gradio dawał gr.Progress
    progress: Mapped[int] = mapped_column(Integer, default=0)      # 0-100
    step: Mapped[str] = mapped_column(String(120), default="")     # "transkrybuję fragment 3/8"
    partial: Mapped[str | None] = mapped_column(Text, nullable=True)  # tekst pojawiający się na żywo


class AppSession(Base):
    """Dla apek typu 'session' - np. trener NVC.

    Cały stan agentów siedzi w polu 'state'. Hub nie wie i nie musi wiedzieć,
    co tam jest - to prywatna sprawa apki.
    """

    __tablename__ = "app_sessions"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    app_slug: Mapped[str] = mapped_column(String(64), index=True)
    status: Mapped[str] = mapped_column(String(16), default="active")  # active|finished
    state: Mapped[dict] = mapped_column(JSON, default=dict)
    transcript: Mapped[list] = mapped_column(JSON, default=list)  # historia wymiany
    turns: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
