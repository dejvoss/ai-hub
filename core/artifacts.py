"""Magazyn artefaktów - wspólny format wyników wszystkich apek."""
from __future__ import annotations

import os
import uuid
from pathlib import Path

from sqlalchemy.orm import Session

from core.config import FILES_DIR
from core.models import Artifact, User

# Wgrany plik żyje na dysku przez cały czas trwania zadania. Bez ograniczenia
# jedno żądanie potrafi zapełnić wolumen - kopiowanie strumienia nie wie, kiedy
# przestać. Nadpisz przez HUB_MAX_UPLOAD_MB.
MAX_UPLOAD_BYTES = int(os.getenv("HUB_MAX_UPLOAD_MB", "500")) * 1024 * 1024


class UploadTooLarge(Exception):
    pass


class ArtifactStore:
    def __init__(self, db: Session, user: User):
        self.db = db
        self.user = user

    def save(
        self,
        *,
        app_slug: str,
        type: str,
        title: str = "",
        content: str | None = None,
        path: str | None = None,
        meta: dict | None = None,
        parent_id: str | None = None,
    ) -> Artifact:
        art = Artifact(
            user_id=self.user.id,
            app_slug=app_slug,
            type=type,
            title=title[:255],
            content=content,
            path=path,
            meta=meta or {},
            parent_id=parent_id,
        )
        self.db.add(art)
        self.db.commit()
        return art

    def get(self, artifact_id: str) -> Artifact | None:
        """Zawsze filtruje po użytkowniku - nikt nie podejrzy cudzego artefaktu
        przez podmianę id w URL-u."""
        return (
            self.db.query(Artifact)
            .filter(Artifact.id == artifact_id, Artifact.user_id == self.user.id)
            .one_or_none()
        )

    def list(self, types: list[str] | None = None, limit: int = 50) -> list[Artifact]:
        q = self.db.query(Artifact).filter(Artifact.user_id == self.user.id)
        if types:
            q = q.filter(Artifact.type.in_(types))
        return q.order_by(Artifact.created_at.desc()).limit(limit).all()

    def store_bytes(self, suffix: str, data: bytes) -> str:
        """Zapisuje plik zrobiony przez apkę (PDF, SRT) i zwraca ścieżkę.

        Apka nie składa ścieżek sama: nazwa jest losowa i zawsze wewnątrz
        FILES_DIR, więc trasa pobierania może sprawdzić jednym warunkiem,
        czy plik na pewno pochodzi z magazynu huba.
        """
        dest = FILES_DIR / f"{uuid.uuid4().hex}{suffix[:16]}"
        dest.write_bytes(data)
        return str(dest)

    def store_upload(self, filename: str, fileobj) -> str:
        """Zapisuje wgrany plik i zwraca ścieżkę. Plik na dysku, ścieżka w bazie.

        Nazwa od użytkownika służy wyłącznie do odczytania rozszerzenia - sama
        nazwa jest losowa, więc nie da się nią wyjść poza katalog. Kopiujemy
        porcjami i przerywamy po przekroczeniu limitu.
        """
        suffix = Path(filename).suffix[:16]
        dest = FILES_DIR / f"{uuid.uuid4().hex}{suffix}"
        written = 0
        try:
            with dest.open("wb") as out:
                while chunk := fileobj.read(1024 * 1024):
                    written += len(chunk)
                    if written > MAX_UPLOAD_BYTES:
                        raise UploadTooLarge(
                            f"Plik jest za duży (limit {MAX_UPLOAD_BYTES // 1024 // 1024} MB)"
                        )
                    out.write(chunk)
        except Exception:
            dest.unlink(missing_ok=True)
            raise
        return str(dest)
