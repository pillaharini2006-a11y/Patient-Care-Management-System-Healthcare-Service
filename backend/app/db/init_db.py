"""Database bootstrap utilities (BACKEND_ARCHITECTURE.md §1).

Connectivity verification and first-run seeding only. This module never
calls `Base.metadata.create_all()` — schema changes are exclusively Alembic
migrations (ARCHITECTURE.md §6); nothing here creates or alters a table.
"""

from __future__ import annotations

from collections.abc import Callable

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.models.enums import UserRole
from app.models.user import User

logger = get_logger(__name__)

DEFAULT_ADMIN_USERNAME = "admin"
# `.local` is on email_validator's hardcoded, non-overridable
# SPECIAL_USE_DOMAIN_NAMES list (RFC 6762 mDNS) — Pydantic's `EmailStr`
# rejects it unconditionally, which 500'd every endpoint serializing this
# seeded account (`/auth/me`, `/admin/users`). `.internal` is not on that
# list and carries the same "not a real deliverable address" intent.
DEFAULT_ADMIN_EMAIL = "admin@smartcare.internal"
DEFAULT_ADMIN_FULL_NAME = "System Administrator"


def check_database_connection(db: Session) -> bool:
    """Verify the database is reachable by running a trivial query.

    Args:
        db: An open SQLAlchemy session.

    Returns:
        True once the query succeeds.

    Raises:
        sqlalchemy.exc.SQLAlchemyError: If the database is unreachable or
            rejects the connection.
    """
    db.execute(text("SELECT 1"))
    logger.info("database_connection_verified")
    return True


def seed_default_admin(
    db: Session,
    *,
    hash_password: Callable[[str], str],
    default_password: str,
) -> User | None:
    """Create the initial admin account if no admin user exists yet.

    Idempotent — a no-op once any admin account exists. Takes a
    `hash_password` callable instead of importing `app.core.security`
    directly, so this module has no dependency on the authentication layer
    (Module 6) and stays independently testable.

    Args:
        db: An open SQLAlchemy session.
        hash_password: Callable that hashes a plaintext password (bcrypt).
        default_password: Plaintext password to assign to the seeded admin;
            the caller is responsible for sourcing this from configuration,
            never a hardcoded literal outside local development.

    Returns:
        The newly created `User`, or `None` if an admin already existed.
    """
    existing_admin = db.query(User).filter(User.role == UserRole.admin).first()
    if existing_admin is not None:
        logger.debug("default_admin_seed_skipped", reason="admin_already_exists")
        return None

    admin_user = User(
        full_name=DEFAULT_ADMIN_FULL_NAME,
        username=DEFAULT_ADMIN_USERNAME,
        email=DEFAULT_ADMIN_EMAIL,
        hashed_password=hash_password(default_password),
        role=UserRole.admin,
        is_active=True,
    )
    db.add(admin_user)
    db.commit()
    db.refresh(admin_user)
    logger.info("default_admin_seeded", username=DEFAULT_ADMIN_USERNAME)
    return admin_user
