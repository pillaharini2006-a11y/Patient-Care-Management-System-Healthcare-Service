"""Data access for `PatientProfile` (BACKEND_ARCHITECTURE.md §6).

Every read method eager-loads `.user` (via `joinedload`) since
`PatientProfileDetail` needs `full_name`/`username`/`email` from the
related `User` row — avoids an N+1 lazy-load per listed row.
"""

from __future__ import annotations

import uuid as uuid_pkg

from sqlalchemy import func, select
from sqlalchemy.orm import joinedload

from app.models.profile import PatientProfile
from app.models.user import User
from app.repositories.base import BaseRepository


class PatientRepository(BaseRepository[PatientProfile]):
    """Repository for the `patient_profiles` table."""

    model = PatientProfile

    def get_by_uuid(self, profile_uuid: uuid_pkg.UUID) -> PatientProfile | None:
        """Fetch a patient profile by its public UUID, with `.user` loaded.

        Args:
            profile_uuid: The profile's external-facing identifier.

        Returns:
            The matching `PatientProfile`, or None if no row has that uuid.
        """
        stmt = (
            select(PatientProfile).options(joinedload(PatientProfile.user)).where(PatientProfile.uuid == profile_uuid)
        )
        return self.db.execute(stmt).unique().scalar_one_or_none()

    def get_by_user_id(self, user_id: int) -> PatientProfile | None:
        """Fetch a patient profile by its owning account's internal id.

        Args:
            user_id: Internal `users.id` of the patient's account.

        Returns:
            The matching `PatientProfile`, or None if this account has no profile.
        """
        stmt = select(PatientProfile).options(joinedload(PatientProfile.user)).where(PatientProfile.user_id == user_id)
        return self.db.execute(stmt).unique().scalar_one_or_none()

    def list_filtered(self, *, search: str | None, limit: int, offset: int) -> tuple[list[PatientProfile], int]:
        """List patient profiles, optionally text-filtered, paginated, newest first.

        Args:
            search: Case-insensitive substring match against the patient's
                full name, username, or email, or None to skip.
            limit: Max rows to return.
            offset: Rows to skip.

        Returns:
            A tuple of (this page of `PatientProfile` rows with `.user`
            loaded, total matching row count across all pages).
        """
        count_stmt = select(func.count(PatientProfile.id))
        page_stmt = select(PatientProfile).options(joinedload(PatientProfile.user))

        if search:
            pattern = f"%{search}%"
            condition = (
                (User.full_name.ilike(pattern)) | (User.username.ilike(pattern)) | (User.email.ilike(pattern))
            )
            count_stmt = count_stmt.join(PatientProfile.user).where(condition)
            page_stmt = page_stmt.join(PatientProfile.user).where(condition)

        total = self.db.execute(count_stmt).scalar_one()
        page_stmt = page_stmt.order_by(PatientProfile.created_at.desc()).limit(limit).offset(offset)
        items = list(self.db.execute(page_stmt).unique().scalars().all())
        return items, total
