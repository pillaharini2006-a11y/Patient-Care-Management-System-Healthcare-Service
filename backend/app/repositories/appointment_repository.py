"""Data access for `Appointment` (BACKEND_ARCHITECTURE.md §6, Module 11).

Every read method eager-loads `.patient`/`.doctor` (and their `.user`) since
`AppointmentOut` needs patient/doctor names — avoids an N+1 lazy-load per
listed row. Conflict/relationship queries here are pure data-access: they
return booleans or rows, never raise or decide anything — `AppointmentService`
owns the business decision of what to do with the result
(docs/BACKEND_ARCHITECTURE.md §6).
"""

from __future__ import annotations

import uuid as uuid_pkg
from datetime import datetime, timedelta, timezone

from sqlalchemy import and_, func, select
from sqlalchemy.orm import joinedload

from app.models.appointment import Appointment
from app.models.enums import AppointmentStatus
from app.repositories.base import BaseRepository

_NON_BLOCKING_STATUSES = (AppointmentStatus.cancelled, AppointmentStatus.no_show)

# Mirrors AppointmentBookRequest.duration_minutes's `le=180` bound
# (app/schemas/appointment.py) — the widest an existing appointment could
# possibly be, used only to size the SQL pre-filter window in
# `exists_overlapping` below, not as a business rule in its own right.
_MAX_APPOINTMENT_DURATION_MINUTES = 180

_EAGER = (joinedload(Appointment.patient), joinedload(Appointment.doctor))


class AppointmentRepository(BaseRepository[Appointment]):
    """Repository for the `appointments` table."""

    model = Appointment

    def get_by_uuid(self, appointment_uuid: uuid_pkg.UUID) -> Appointment | None:
        """Fetch an appointment by its public UUID, with patient/doctor loaded.

        Args:
            appointment_uuid: The appointment's external-facing identifier.

        Returns:
            The matching `Appointment`, or None if no row has that uuid.
        """
        stmt = select(Appointment).options(*_EAGER).where(Appointment.uuid == appointment_uuid)
        return self.db.execute(stmt).unique().scalar_one_or_none()

    def list_by_patient(
        self, *, patient_id: int, status: AppointmentStatus | None, limit: int, offset: int
    ) -> tuple[list[Appointment], int]:
        """List a patient's appointments, optionally status-filtered, newest first.

        Args:
            patient_id: Internal `patient_profiles.id` of the patient.
            status: Optional exact-status filter, or None to skip.
            limit: Max rows to return.
            offset: Rows to skip.

        Returns:
            A tuple of (this page of `Appointment` rows, total matching count).
        """
        return self._list_filtered(patient_id=patient_id, doctor_id=None, status=status, limit=limit, offset=offset)

    def list_by_doctor(
        self, *, doctor_id: int, status: AppointmentStatus | None, limit: int, offset: int
    ) -> tuple[list[Appointment], int]:
        """List a doctor's appointments, optionally status-filtered, newest first.

        Args:
            doctor_id: Internal `doctor_profiles.id` of the doctor.
            status: Optional exact-status filter, or None to skip.
            limit: Max rows to return.
            offset: Rows to skip.

        Returns:
            A tuple of (this page of `Appointment` rows, total matching count).
        """
        return self._list_filtered(patient_id=None, doctor_id=doctor_id, status=status, limit=limit, offset=offset)

    def list_all(
        self,
        *,
        patient_id: int | None,
        doctor_id: int | None,
        status: AppointmentStatus | None,
        limit: int,
        offset: int,
    ) -> tuple[list[Appointment], int]:
        """List every appointment, optionally filtered (admin-only use).

        Args:
            patient_id: Optional exact `patient_profiles.id` filter.
            doctor_id: Optional exact `doctor_profiles.id` filter.
            status: Optional exact-status filter.
            limit: Max rows to return.
            offset: Rows to skip.

        Returns:
            A tuple of (this page of `Appointment` rows, total matching count).
        """
        return self._list_filtered(patient_id=patient_id, doctor_id=doctor_id, status=status, limit=limit, offset=offset)

    def _list_filtered(
        self,
        *,
        patient_id: int | None,
        doctor_id: int | None,
        status: AppointmentStatus | None,
        limit: int,
        offset: int,
    ) -> tuple[list[Appointment], int]:
        conditions = []
        if patient_id is not None:
            conditions.append(Appointment.patient_id == patient_id)
        if doctor_id is not None:
            conditions.append(Appointment.doctor_id == doctor_id)
        if status is not None:
            conditions.append(Appointment.status == status)

        count_stmt = select(func.count(Appointment.id))
        page_stmt = select(Appointment).options(*_EAGER)
        if conditions:
            count_stmt = count_stmt.where(and_(*conditions))
            page_stmt = page_stmt.where(and_(*conditions))

        total = self.db.execute(count_stmt).scalar_one()
        page_stmt = page_stmt.order_by(Appointment.scheduled_at.desc()).limit(limit).offset(offset)
        items = list(self.db.execute(page_stmt).unique().scalars().all())
        return items, total

    def exists_overlapping(
        self,
        *,
        doctor_id: int,
        starts_at: datetime,
        ends_at: datetime,
        exclude_appointment_id: int | None = None,
    ) -> bool:
        """Check whether a doctor already has a blocking appointment in `[starts_at, ends_at)`.

        Two appointments overlap when one starts before the other ends, in
        both directions. `cancelled`/`no_show` appointments never block a
        new booking — they represent slots the doctor is not actually
        occupied for.

        Implementation note: this used to compute each existing
        appointment's end instant in SQL via PostgreSQL's `make_interval()`
        — a function with no MySQL equivalent (and no portable SQLAlchemy
        "add N minutes, where N is itself a column" expression exists
        either). Rather than hand-writing MySQL-specific `INTERVAL`
        arithmetic, the SQL side only narrows candidates by `scheduled_at`
        (a plain, fully portable comparison) using a safety margin wide
        enough to catch every appointment that could possibly overlap; the
        exact per-row overlap test (which needs each row's own duration)
        runs in Python on that small, already-narrowed result set — a
        doctor's appointments within one lookback window is always a small
        number of rows, so this trades a few extra fetched rows for not
        needing any dialect-specific SQL at all.

        Args:
            doctor_id: Internal `doctor_profiles.id` of the doctor.
            starts_at: Candidate slot's start instant.
            ends_at: Candidate slot's end instant (`starts_at + duration`).
            exclude_appointment_id: An appointment id to exclude from the
                check — the appointment being rescheduled, so it doesn't
                conflict with itself.

        Returns:
            True if a blocking appointment already occupies any part of the
            candidate slot.
        """
        prefilter_start = starts_at - timedelta(minutes=_MAX_APPOINTMENT_DURATION_MINUTES)
        conditions = [
            Appointment.doctor_id == doctor_id,
            Appointment.status.notin_(_NON_BLOCKING_STATUSES),
            Appointment.scheduled_at < ends_at,
            Appointment.scheduled_at > prefilter_start,
        ]
        if exclude_appointment_id is not None:
            conditions.append(Appointment.id != exclude_appointment_id)

        stmt = select(Appointment.scheduled_at, Appointment.duration_minutes).where(and_(*conditions))
        for existing_start, existing_duration in self.db.execute(stmt):
            # MySQL's DATETIME has no timezone concept — pymysql always
            # deserializes it as a naive datetime, even though the value it
            # holds is UTC by convention (DATABASE_DESIGN.md §15.2's
            # TIMESTAMPTZ note). `starts_at`/`ends_at` are always
            # tz-aware by the time they reach this method (normalized in
            # `AppointmentService._validate_slot`), so comparing them
            # directly against a naive `existing_start` raises
            # `TypeError: can't compare offset-naive and offset-aware
            # datetimes` — caught only by a real MySQL row existing to
            # compare against, never by the mocked-repository unit tests.
            if existing_start.tzinfo is None:
                existing_start = existing_start.replace(tzinfo=timezone.utc)
            if existing_start + timedelta(minutes=existing_duration) > starts_at:
                return True
        return False

    def doctor_has_treated_patient(self, *, doctor_id: int, patient_id: int) -> bool:
        """Check whether a doctor has any appointment (past or future) with a patient.

        This is the relationship-check primitive
        docs/AUTHORIZATION_GUIDE.md §4 requires every future module
        (Medical Records, Prescriptions, Health Metrics, Reports, AI
        Assistant) to reuse instead of an unrestricted doctor-to-patient
        lookup — a doctor may access a patient's data only through a
        connection this method can confirm.

        Args:
            doctor_id: Internal `doctor_profiles.id` of the doctor.
            patient_id: Internal `patient_profiles.id` of the patient.

        Returns:
            True if at least one appointment links this doctor and patient,
            regardless of status (even a cancelled appointment establishes
            that the doctor was assigned to this patient).
        """
        stmt = (
            select(Appointment.id)
            .where(and_(Appointment.doctor_id == doctor_id, Appointment.patient_id == patient_id))
            .limit(1)
        )
        return self.db.execute(stmt).scalar_one_or_none() is not None

    def count_by_status(self, *, patient_id: int | None, doctor_id: int | None) -> dict[str, int]:
        """Count appointments per status, optionally scoped to one patient or doctor.

        Backs the AI Assistant's "how many completed/pending appointments"
        questions (`get_appointment_stats` in `app/ai/tools.py`) and any
        future REST use of the same aggregate. Every key in the returned
        dict comes from iterating the real `AppointmentStatus` enum, not a
        hardcoded string list — a status this dict doesn't have zero counts
        for would mean the enum itself changed, not a gap in this query.

        Args:
            patient_id: If given, count only this patient's appointments.
            doctor_id: If given, count only this doctor's appointments.
                Passing both is not a supported combination — callers scope
                by exactly one dimension (patient's own view, doctor's own
                view) or neither (admin, clinic-wide).

        Returns:
            `{status.value: count}` for every `AppointmentStatus` member,
            `0` for statuses with no matching rows.
        """
        conditions = []
        if patient_id is not None:
            conditions.append(Appointment.patient_id == patient_id)
        if doctor_id is not None:
            conditions.append(Appointment.doctor_id == doctor_id)

        stmt = select(Appointment.status, func.count(Appointment.id)).group_by(Appointment.status)
        if conditions:
            stmt = stmt.where(and_(*conditions))

        counts = {status.value: 0 for status in AppointmentStatus}
        for status, count in self.db.execute(stmt).all():
            counts[status.value] = count
        return counts
