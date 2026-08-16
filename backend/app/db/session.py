"""Database engine and session management (BACKEND_ARCHITECTURE.md §1, ARCHITECTURE.md §6).

One pooled `Engine` per process, configured from `Settings`. One `Session`
per request, obtained via the `get_db` FastAPI dependency and always closed
in a `finally` block — no process-wide shared session, no request ever
reuses another request's connection.
"""

from __future__ import annotations

from collections.abc import Generator

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.core.logging import get_logger

logger = get_logger(__name__)

_settings = get_settings()

engine: Engine = create_engine(
    _settings.DATABASE_URL,
    pool_size=_settings.DATABASE_POOL_SIZE,
    max_overflow=_settings.DATABASE_MAX_OVERFLOW,
    pool_timeout=_settings.DATABASE_POOL_TIMEOUT_SECONDS,
    pool_pre_ping=True,
    # MySQL's `wait_timeout` (default 8h, often much lower on managed
    # instances) closes idle connections server-side without telling the
    # client; `pool_recycle` proactively discards pooled connections older
    # than this many seconds so the pool never hands out one the server has
    # already dropped. `pool_pre_ping` alone (kept from the PostgreSQL-era
    # config) already catches this on next checkout, but recycling avoids
    # even that one failed-ping round trip.
    pool_recycle=3600,
    echo=_settings.DATABASE_ECHO,
)

# `expire_on_commit=False`: repositories commit and return ORM objects that
# the service layer then reads (to build response DTOs) within the same
# request. With the default `True`, that first post-commit attribute access
# would trigger an extra implicit SELECT per object; `False` avoids it since
# the session stays open for the lifetime of the request regardless.
SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding one `Session` per request.

    Rolls back on any unhandled exception so a failed request never leaves
    a partially-applied transaction open, then always closes the session.

    Yields:
        An open SQLAlchemy `Session`, scoped to the current request.
    """
    db = SessionLocal()
    try:
        yield db
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


@event.listens_for(engine, "connect")
def _log_new_connection(dbapi_connection: object, connection_record: object) -> None:
    """Structured debug log whenever the pool opens a new physical connection."""
    logger.debug("database_connection_opened")
