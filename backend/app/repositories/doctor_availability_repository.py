"""Data access for `DoctorAvailability` (BACKEND_ARCHITECTURE.md §6, Module 11).

Backs `AppointmentService`'s time-slot validation — "is this doctor even
open at this day/time" — a pure query, no business decision, matching the
repository-layer rule the rest of this codebase follows.
"""

from __future__ import annotations

from sqlalchemy import select

from app.models.hospital import DoctorAvailability
from app.repositories.base import BaseRepository


class DoctorAvailabilityRepository(BaseRepository[DoctorAvailability]):
    """Repository for the `doctor_availability` table."""

    model = DoctorAvailability

    def list_active_for_day(self, *, doctor_id: int, day_of_week: int) -> list[DoctorAvailability]:
        """List a doctor's active availability windows for one weekday.

        Args:
            doctor_id: Internal `doctor_profiles.id` of the doctor.
            day_of_week: 0 (Monday) through 6 (Sunday), matching
                `DoctorAvailability.day_of_week`'s convention.

        Returns:
            The doctor's active `DoctorAvailability` rows for that weekday,
            ordered by start time. Empty if the doctor has none configured.
        """
        stmt = (
            select(DoctorAvailability)
            .where(
                DoctorAvailability.doctor_id == doctor_id,
                DoctorAvailability.day_of_week == day_of_week,
                DoctorAvailability.is_active.is_(True),
            )
            .order_by(DoctorAvailability.start_time)
        )
        return list(self.db.execute(stmt).scalars().all())

    def has_any_configured(self, *, doctor_id: int) -> bool:
        """Check whether a doctor has configured any availability at all.

        Used so a doctor with no `doctor_availability` rows yet (schedule
        not configured) doesn't have every booking attempt rejected as
        "outside working hours" — see `AppointmentService`'s docstring for
        the policy this backs.

        Args:
            doctor_id: Internal `doctor_profiles.id` of the doctor.

        Returns:
            True if at least one `DoctorAvailability` row exists for this
            doctor, active or not.
        """
        stmt = select(DoctorAvailability.id).where(DoctorAvailability.doctor_id == doctor_id).limit(1)
        return self.db.execute(stmt).scalar_one_or_none() is not None
