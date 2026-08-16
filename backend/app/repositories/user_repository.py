"""Data access for `User` (BACKEND_ARCHITECTURE.md §6).

Covers what Module 6 (Authentication) needs — lookups by
username/email/uuid, existence checks, and `last_login_at` bookkeeping —
plus (Module 8) admin-facing filtered/paginated listing. Activation and
deactivation are plain attribute writes on an already-loaded `User`
(`UserService` sets `is_active` directly), so no separate repository
method is needed for them.
"""

from __future__ import annotations

import uuid as uuid_pkg
from datetime import datetime, timezone

from sqlalchemy import func, or_, select

from app.models.enums import UserRole
from app.models.user import User
from app.repositories.base import BaseRepository


class UserRepository(BaseRepository[User]):
    """Repository for the `users` table."""

    model = User

    def get_by_username(self, username: str) -> User | None:
        """Fetch a user by their unique username.

        Args:
            username: The login username.

        Returns:
            The matching `User`, or None if no account has that username.
        """
        stmt = select(User).where(User.username == username)
        return self.db.execute(stmt).scalar_one_or_none()

    def get_by_email(self, email: str) -> User | None:
        """Fetch a user by their unique email address.

        Args:
            email: The account's email address.

        Returns:
            The matching `User`, or None if no account has that email.
        """
        stmt = select(User).where(User.email == email)
        return self.db.execute(stmt).scalar_one_or_none()

    def get_by_uuid(self, user_uuid: uuid_pkg.UUID) -> User | None:
        """Fetch a user by their public UUID.

        Args:
            user_uuid: The account's external-facing identifier.

        Returns:
            The matching `User`, or None if no account has that uuid.
        """
        stmt = select(User).where(User.uuid == user_uuid)
        return self.db.execute(stmt).scalar_one_or_none()

    def username_exists(self, username: str) -> bool:
        """Check whether a username is already taken.

        Args:
            username: The candidate username.

        Returns:
            True if an account with this username already exists.
        """
        return self.get_by_username(username) is not None

    def email_exists(self, email: str) -> bool:
        """Check whether an email address is already registered.

        Args:
            email: The candidate email address.

        Returns:
            True if an account with this email already exists.
        """
        return self.get_by_email(email) is not None

    def list_filtered(
        self,
        *,
        role: UserRole | None,
        is_active: bool | None,
        search: str | None,
        limit: int,
        offset: int,
    ) -> tuple[list[User], int]:
        """List users matching optional filters, paginated, newest first.

        A single flexible query rather than separate `list_by_role`/
        `list_active`/... methods — one query that can't drift out of sync
        with the others as filters are added.

        Args:
            role: Restrict to this role, or None for any role.
            is_active: Restrict to this active status, or None for either.
            search: Case-insensitive substring match against username,
                full name, or email, or None to skip text search.
            limit: Max rows to return.
            offset: Rows to skip.

        Returns:
            A tuple of (this page of `User` rows, total matching row count
            across all pages).
        """
        stmt = select(User)
        if role is not None:
            stmt = stmt.where(User.role == role)
        if is_active is not None:
            stmt = stmt.where(User.is_active == is_active)
        if search:
            pattern = f"%{search}%"
            stmt = stmt.where(
                or_(User.username.ilike(pattern), User.full_name.ilike(pattern), User.email.ilike(pattern))
            )

        total = self.db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
        page_stmt = stmt.order_by(User.created_at.desc()).limit(limit).offset(offset)
        items = list(self.db.execute(page_stmt).scalars().all())
        return items, total

    def update_last_login(self, user: User) -> User:
        """Stamp `last_login_at` with the current time.

        Args:
            user: A previously loaded `User` instance.

        Returns:
            The same instance, with `last_login_at` updated.
        """
        user.last_login_at = datetime.now(timezone.utc)
        self.db.flush()
        return user
