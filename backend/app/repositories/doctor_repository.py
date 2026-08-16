"""Data access for `DoctorProfile` (BACKEND_ARCHITECTURE.md §6).

Every read method eager-loads `.user` (via `joinedload`) since every
response DTO (`DoctorDirectoryEntry`, `DoctorProfileDetail`) needs
`full_name`/`username`/`email` from the related `User` row — avoids an
N+1 lazy-load per directory row.
"""

from __future__ import annotations

import uuid as uuid_pkg

from sqlalchemy import and_, func, select
from sqlalchemy.orm import joinedload

from app.models.profile import DoctorProfile
from app.models.user import User
from app.repositories.base import BaseRepository


class DoctorRepository(BaseRepository[DoctorProfile]):
    """Repository for the `doctor_profiles` table."""

    model = DoctorProfile

    def get_by_uuid(self, profile_uuid: uuid_pkg.UUID) -> DoctorProfile | None:
        """Fetch a doctor profile by its public UUID, with `.user` loaded.

        Args:
            profile_uuid: The profile's external-facing identifier.

        Returns:
            The matching `DoctorProfile`, or None if no row has that uuid.
        """
        stmt = select(DoctorProfile).options(joinedload(DoctorProfile.user)).where(DoctorProfile.uuid == profile_uuid)
        return self.db.execute(stmt).unique().scalar_one_or_none()

    def get_by_user_id(self, user_id: int) -> DoctorProfile | None:
        """Fetch a doctor profile by its owning account's internal id.

        Args:
            user_id: Internal `users.id` of the doctor's account.

        Returns:
            The matching `DoctorProfile`, or None if this account has no profile.
        """
        stmt = select(DoctorProfile).options(joinedload(DoctorProfile.user)).where(DoctorProfile.user_id == user_id)
        return self.db.execute(stmt).unique().scalar_one_or_none()

    def license_number_exists(self, license_number: str) -> bool:
        """Check whether a license number is already registered to a doctor.

        Args:
            license_number: The candidate license number.

        Returns:
            True if a `DoctorProfile` already has this license number.
        """
        stmt = select(DoctorProfile.id).where(DoctorProfile.license_number == license_number)
        return self.db.execute(stmt).scalar_one_or_none() is not None

    def list_filtered(
        self,
        *,
        specialization: str | None,
        search: str | None,
        limit: int,
        offset: int,
    ) -> tuple[list[DoctorProfile], int]:
        """List doctor profiles matching optional filters, paginated, newest first.

        Args:
            specialization: Case-insensitive substring match against
                `specialization`, or None to skip.
            search: Case-insensitive substring match against the doctor's
                full name or specialization, or None to skip.
            limit: Max rows to return.
            offset: Rows to skip.

        Returns:
            A tuple of (this page of `DoctorProfile` rows with `.user`
            loaded, total matching row count across all pages).
        """
        needs_user_join = bool(search)
        conditions = []
        if specialization:
            conditions.append(DoctorProfile.specialization.ilike(f"%{specialization}%"))
        if search:
            pattern = f"%{search}%"
            conditions.append((User.full_name.ilike(pattern)) | (DoctorProfile.specialization.ilike(pattern)))

        count_stmt = select(func.count(DoctorProfile.id))
        page_stmt = select(DoctorProfile).options(joinedload(DoctorProfile.user))
        if needs_user_join:
            count_stmt = count_stmt.join(DoctorProfile.user)
            page_stmt = page_stmt.join(DoctorProfile.user)
        if conditions:
            count_stmt = count_stmt.where(and_(*conditions))
            page_stmt = page_stmt.where(and_(*conditions))

        total = self.db.execute(count_stmt).scalar_one()
        page_stmt = page_stmt.order_by(DoctorProfile.created_at.desc()).limit(limit).offset(offset)
        items = list(self.db.execute(page_stmt).unique().scalars().all())
        return items, total
