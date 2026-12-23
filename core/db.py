from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from core.config import get_settings
from core.models import Base

settings = get_settings()
_connect_args = {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}

engine = create_engine(settings.database_url, connect_args=_connect_args, future=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


if settings.database_url.startswith("sqlite"):

    @event.listens_for(engine, "connect")
    def _sqlite_pragmas(dbapi_connection, _record):
        """Ustawienia bez których SQLite nie znosi zadań w tle.

        Domyślny dziennik rollback blokuje czytelników na czas każdego zapisu,
        a hub pisze często: postęp zadania, strumień częściowego wyniku, licznik
        limitu - podczas gdy przeglądarka odpytuje status co sekundę. Efektem są
        błędy "database is locked".

        WAL pozwala czytać w trakcie zapisu. busy_timeout każe czekać na wolną
        blokadę zamiast natychmiast zgłaszać błąd. synchronous=NORMAL to
        bezpieczny kompromis przy WAL.
        """
        cur = dbapi_connection.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA synchronous=NORMAL")
        cur.execute("PRAGMA busy_timeout=5000")
        cur.close()


def init_db() -> None:
    Base.metadata.create_all(engine)
    _add_missing_columns()


def _add_missing_columns() -> None:
    """Bardzo prosta migracja: dokłada kolumny, których brakuje w istniejącej bazie.

    create_all() tworzy tylko brakujące TABELE - nie zauważy nowego pola w tabeli,
    która już istnieje. Bez tego dołożenie kolumny wymagałoby skasowania bazy.
    Gdy schemat zacznie się zmieniać naprawdę często, zamień to na Alembica.
    """
    from sqlalchemy import inspect, text

    inspector = inspect(engine)
    existing_tables = set(inspector.get_table_names())

    with engine.begin() as conn:
        for table in Base.metadata.sorted_tables:
            if table.name not in existing_tables:
                continue
            have = {c["name"] for c in inspector.get_columns(table.name)}
            for column in table.columns:
                if column.name in have:
                    continue
                col_type = column.type.compile(engine.dialect)
                default = ""
                if column.default is not None and getattr(column.default, "is_scalar", False):
                    value = column.default.arg
                    default = f" DEFAULT {value!r}" if isinstance(value, str) else f" DEFAULT {value}"
                conn.execute(
                    text(f'ALTER TABLE {table.name} ADD COLUMN {column.name} {col_type}{default}')
                )


def get_db() -> Iterator[Session]:
    """Zależność FastAPI."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def session_scope() -> Iterator[Session]:
    """Do użycia poza requestem - zadania w tle, skrypty, notebooki."""
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
