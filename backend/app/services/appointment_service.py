"""Appointment business logic (BACKEND_ARCHITECTURE.md §7, Module 11).

This module is the authorization bridge every future clinical module
(Medical Records, Prescriptions, Health Metrics, Reports, AI Assistant)
must build on: `AppointmentRepository.doctor_has_treated_patient` is the
one place "does this doctor have any legitimate connection to this
patient" is answered, so later modules query *through* an appointment
relationship rather than allowing a doctor to look up any patient by id
(docs/AUTHORIZATION_GUIDE.md §4).

Validation split, per BACKEND_ARCHITECTURE.md §14's structural/business-rule
divide: duration bounds and field shapes are enforced by
`app/schemas/appointment.py` (Pydantic); everything that needs DB state —
conflict detection, availability, active-account checks, status
transitions — lives here.
"""

from __future__ import annotations

import uuid as uuid_pkg
from datetime import datetime, timedelta, timezone

from app.core.authorization import ensure_owner
from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.core.logging import get_logger
from app.models.appointment import Appointment
from app.models.enums import AppointmentStatus, AppointmentType, NotificationType, UserRole
from app.models.notification import Notification
from app.models.profile import DoctorProfile, PatientProfile
from app.models.user import User
from app.repositories.appointment_repository import AppointmentRepository
from app.repositories.doctor_availability_repository import DoctorAvailabilityRepository
from app.repositories.doctor_repository import DoctorRepository
from app.repositories.notification_repository import NotificationRepository
from app.repositories.patient_repository import PatientRepository
from app.schemas.appointment import (
    AdminAppointmentBookRequest,
    AppointmentAssignDoctorRequest,
    AppointmentBookRequest,
    AppointmentCancelRequest,
    AppointmentRescheduleRequest,
    AppointmentStatusUpdateRequest,
    ConsultationNotesUpdateRequest,
)

logger = get_logger(__name__)

# Statuses a doctor may transition *into*, keyed by the status the
# appointment currently holds. Absent-from-this-map (`completed`,
# `cancelled`, `no_show`) means terminal — no further transition accepted.
_DOCTOR_ALLOWED_TRANSITIONS: dict[AppointmentStatus, set[AppointmentStatus]] = {
    AppointmentStatus.scheduled: {AppointmentStatus.confirmed, AppointmentStatus.cancelled, AppointmentStatus.no_show},
    AppointmentStatus.confirmed: {
        AppointmentStatus.checked_in,
        AppointmentStatus.cancelled,
        AppointmentStatus.no_show,
    },
    AppointmentStatus.checked_in: {AppointmentStatus.completed, AppointmentStatus.no_show},
    AppointmentStatus.rescheduled: {
        AppointmentStatus.confirmed,
        AppointmentStatus.checked_in,
        AppointmentStatus.cancelled,
        AppointmentStatus.no_show,
    },
}

_TERMINAL_STATUSES = (AppointmentStatus.completed, AppointmentStatus.cancelled, AppointmentStatus.no_show)
_CANCELLABLE_STATUSES = (AppointmentStatus.scheduled, AppointmentStatus.confirmed, AppointmentStatus.rescheduled)


class AppointmentService:
    """Booking, conflict/availability validation, status workflow, ownership checks.

    Authorization note: `book_for_self`/`list_my_appointments_as_patient`/
    `list_my_appointments_as_doctor` are inherently self-scoped (no id
    parameter, resolved from `current_user`) — Layer 1 (`require_patient`/
    `require_doctor` on the route) is sufficient, same reasoning as
    `DoctorService.get_my_profile`. Every method that loads one specific
    appointment by id (`get_appointment`, `cancel`, `update_status`,
    `add_consultation_notes`) calls `ensure_owner` (Layer 2) immediately
    after loading it, before any mutation.
    """

    def __init__(
        self,
        *,
        appointment_repository: AppointmentRepository,
        patient_repository: PatientRepository,
        doctor_repository: DoctorRepository,
        availability_repository: DoctorAvailabilityRepository,
        notification_repository: NotificationRepository | None = None,
    ) -> None:
        """Wire the service to its repositories.

        Args:
            appointment_repository: Data access for `appointments`.
            patient_repository: Data access for `patient_profiles` — used
                to resolve `current_user`/payload ids to patient rows.
            doctor_repository: Data access for `doctor_profiles` — used to
                resolve payload ids to doctor rows.
            availability_repository: Data access for `doctor_availability` —
                backs the time-slot validation.
            notification_repository: Data access for `notifications`
                (Module 17) — optional (defaults to None) so every existing
                test/call site built before Module 17 keeps working
                unchanged; when absent, booking/cancellation simply don't
                emit a notification row rather than failing.
        """
        self._appointments = appointment_repository
        self._patients = patient_repository
        self._doctors = doctor_repository
        self._notifications = notification_repository
        self._availability = availability_repository

    # --- booking -----------------------------------------------------

    def book_for_self(self, payload: AppointmentBookRequest, *, current_user: User) -> Appointment:
        """Book an appointment as the authenticated patient.

        Args:
            payload: Validated booking payload — `patient_id` is never
                accepted from the client here; the caller's own profile is
                used.
            current_user: The authenticated patient.

        Returns:
            The newly created, `scheduled` `Appointment`.

        Raises:
            NotFoundError: If the caller has no patient profile, or
                `payload.doctor_id` doesn't resolve to a doctor.
            ValidationError: Past slot, inactive doctor/patient, or a slot
                outside the doctor's configured availability.
            ConflictError: The doctor already has a blocking appointment
                in this window.
        """
        patient_profile = self._patients.get_by_user_id(current_user.id)
        if patient_profile is None:
            raise NotFoundError("Patient profile not found")
        return self._book(
            patient_profile=patient_profile,
            doctor_uuid=payload.doctor_id,
            scheduled_at=payload.scheduled_at,
            duration_minutes=payload.duration_minutes,
            appointment_type=payload.appointment_type,
            reason=payload.reason,
        )

    def book_for_patient(self, payload: AdminAppointmentBookRequest) -> Appointment:
        """Book an appointment on behalf of any patient (admin-only).

        Args:
            payload: Validated booking payload, including the target
                `patient_id`.

        Returns:
            The newly created, `scheduled` `Appointment`.

        Raises:
            NotFoundError: If `payload.patient_id`/`payload.doctor_id`
                don't resolve.
            ValidationError: Same slot-validity rules as `book_for_self`.
            ConflictError: Same conflict rule as `book_for_self`.
        """
        patient_profile = self._patients.get_by_uuid(payload.patient_id)
        if patient_profile is None:
            raise NotFoundError("Patient not found")
        return self._book(
            patient_profile=patient_profile,
            doctor_uuid=payload.doctor_id,
            scheduled_at=payload.scheduled_at,
            duration_minutes=payload.duration_minutes,
            appointment_type=payload.appointment_type,
            reason=payload.reason,
        )

    def _book(
        self,
        *,
        patient_profile: PatientProfile,
        doctor_uuid: uuid_pkg.UUID,
        scheduled_at: datetime,
        duration_minutes: int,
        appointment_type: AppointmentType,
        reason: str | None,
    ) -> Appointment:
        doctor_profile = self._doctors.get_by_uuid(doctor_uuid)
        if doctor_profile is None:
            raise NotFoundError("Doctor not found")

        normalized_start = self._validate_slot(
            doctor_profile=doctor_profile,
            patient_profile=patient_profile,
            scheduled_at=scheduled_at,
            duration_minutes=duration_minutes,
        )

        appointment = Appointment(
            patient_id=patient_profile.id,
            doctor_id=doctor_profile.id,
            appointment_type=appointment_type,
            scheduled_at=normalized_start,
            duration_minutes=duration_minutes,
            status=AppointmentStatus.scheduled,
            reason=reason,
        )
        appointment.patient = patient_profile
        appointment.doctor = doctor_profile
        created = self._appointments.create(appointment)
        self._notify(
            user_id=doctor_profile.user_id,
            notification_type=NotificationType.appointment_confirmed,
            title="New appointment booked",
            message=f"{patient_profile.user.full_name} booked an appointment on {normalized_start:%b %d, %Y at %H:%M}.",
            appointment_id=created.id,
        )
        self._appointments.db.commit()
        logger.info(
            "appointment_booked",
            appointment_id=created.id,
            patient_id=patient_profile.id,
            doctor_id=doctor_profile.id,
            scheduled_at=normalized_start.isoformat(),
        )
        return created

    def _validate_slot(
        self,
        *,
        doctor_profile: DoctorProfile,
        patient_profile: PatientProfile,
        scheduled_at: datetime,
        duration_minutes: int,
        exclude_appointment_id: int | None = None,
    ) -> datetime:
        """Run every booking/reschedule business rule; return the normalized start instant.

        Order matters: cheap in-memory checks (active accounts, past-slot)
        run before the two checks that need a query (availability,
        conflict), so an obviously-invalid request never reaches the DB.

        Raises:
            ValidationError: Inactive doctor/patient, a past slot, or a
                slot outside the doctor's configured working hours.
            ConflictError: A blocking appointment already occupies part of
                this window.
        """
        if not doctor_profile.user.is_active:
            raise ValidationError("Cannot book an appointment with an inactive doctor")
        if not patient_profile.user.is_active:
            raise ValidationError("Cannot book an appointment for an inactive patient")

        if scheduled_at.tzinfo is None:
            scheduled_at = scheduled_at.replace(tzinfo=timezone.utc)
        if scheduled_at <= datetime.now(timezone.utc):
            raise ValidationError("Cannot book an appointment in the past")

        ends_at = scheduled_at + timedelta(minutes=duration_minutes)

        if self._availability.has_any_configured(doctor_id=doctor_profile.id):
            day_windows = self._availability.list_active_for_day(
                doctor_id=doctor_profile.id, day_of_week=scheduled_at.weekday()
            )
            fits = any(
                window.start_time <= scheduled_at.time() and ends_at.time() <= window.end_time
                for window in day_windows
            )
            if not fits:
                raise ValidationError("Requested time is outside the doctor's available hours")

        if self._appointments.exists_overlapping(
            doctor_id=doctor_profile.id,
            starts_at=scheduled_at,
            ends_at=ends_at,
            exclude_appointment_id=exclude_appointment_id,
        ):
            raise ConflictError("This time slot conflicts with an existing appointment")

        return scheduled_at

    # --- reads ---------------------------------------------------------

    def get_appointment(self, appointment_uuid: uuid_pkg.UUID, *, current_user: User) -> Appointment:
        """Fetch one appointment, enforcing the caller's relationship to it.

        Args:
            appointment_uuid: The appointment's public UUID.
            current_user: The authenticated caller — admin sees any
                appointment, a doctor only their own (`doctor_id` match), a
                patient only their own (`patient_id` match).

        Returns:
            The matching `Appointment`.

        Raises:
            NotFoundError: If no appointment has that UUID.
            PermissionDeniedError: If the caller isn't admin, the assigned
                doctor, or the booking patient.
        """
        appointment = self._get_or_404(appointment_uuid)
        owner_user_id = (
            appointment.doctor.user_id if current_user.role == UserRole.doctor else appointment.patient.user_id
        )
        ensure_owner(
            current_user=current_user,
            resource_owner_user_id=owner_user_id,
            resource_type="appointment",
            resource_id=appointment.id,
        )
        return appointment

    def list_my_appointments_as_patient(
        self, *, current_user: User, status: AppointmentStatus | None, limit: int, offset: int
    ) -> tuple[list[Appointment], int]:
        """List the calling patient's own appointments, optionally status-filtered."""
        patient_profile = self._patients.get_by_user_id(current_user.id)
        if patient_profile is None:
            raise NotFoundError("Patient profile not found")
        return self._appointments.list_by_patient(
            patient_id=patient_profile.id, status=status, limit=limit, offset=offset
        )

    def list_my_appointments_as_doctor(
        self, *, current_user: User, status: AppointmentStatus | None, limit: int, offset: int
    ) -> tuple[list[Appointment], int]:
        """List the calling doctor's own assigned appointments, optionally status-filtered."""
        doctor_profile = self._doctors.get_by_user_id(current_user.id)
        if doctor_profile is None:
            raise NotFoundError("Doctor profile not found")
        return self._appointments.list_by_doctor(doctor_id=doctor_profile.id, status=status, limit=limit, offset=offset)

    def get_appointment_stats(self, *, current_user: User) -> dict[str, int]:
        """Count the caller's own appointments per status, auto-scoped by role.

        One method, callable by any role, always returning the *correct*
        scope for that role — a patient gets only their own counts, a
        doctor gets only their own, an admin gets the clinic-wide total.
        This is the single source of truth `get_appointment_stats` in
        `app/ai/tools.py` calls for "how many completed/pending
        appointments" — the AI tool never decides scope itself, it just
        forwards `current_user` here exactly as every other tool does.

        Args:
            current_user: The authenticated caller.

        Returns:
            `{status.value: count}` for every `AppointmentStatus` member.

        Raises:
            NotFoundError: A patient/doctor caller has no matching profile.
        """
        if current_user.role == UserRole.patient:
            patient_profile = self._patients.get_by_user_id(current_user.id)
            if patient_profile is None:
                raise NotFoundError("Patient profile not found")
            return self._appointments.count_by_status(patient_id=patient_profile.id, doctor_id=None)
        if current_user.role == UserRole.doctor:
            doctor_profile = self._doctors.get_by_user_id(current_user.id)
            if doctor_profile is None:
                raise NotFoundError("Doctor profile not found")
            return self._appointments.count_by_status(patient_id=None, doctor_id=doctor_profile.id)
        return self._appointments.count_by_status(patient_id=None, doctor_id=None)

    def list_all_appointments(
        self,
        *,
        patient_uuid: uuid_pkg.UUID | None,
        doctor_uuid: uuid_pkg.UUID | None,
        status: AppointmentStatus | None,
        limit: int,
        offset: int,
    ) -> tuple[list[Appointment], int]:
        """List every appointment, optionally filtered by patient/doctor/status (admin-only).

        Raises:
            NotFoundError: If `patient_uuid`/`doctor_uuid` is supplied but
                doesn't resolve to a real profile.
        """
        patient_id = None
        if patient_uuid is not None:
            patient_profile = self._patients.get_by_uuid(patient_uuid)
            if patient_profile is None:
                raise NotFoundError("Patient not found")
            patient_id = patient_profile.id

        doctor_id = None
        if doctor_uuid is not None:
            doctor_profile = self._doctors.get_by_uuid(doctor_uuid)
            if doctor_profile is None:
                raise NotFoundError("Doctor not found")
            doctor_id = doctor_profile.id

        return self._appointments.list_all(
            patient_id=patient_id, doctor_id=doctor_id, status=status, limit=limit, offset=offset
        )

    # --- mutations -------------------------------------------------------

    def cancel(
        self, appointment_uuid: uuid_pkg.UUID, payload: AppointmentCancelRequest, *, current_user: User
    ) -> Appointment:
        """Cancel an appointment — the booking patient (own only) or an admin (any).

        Args:
            appointment_uuid: The appointment's public UUID.
            payload: Cancellation payload (optional reason).
            current_user: The authenticated caller.

        Returns:
            The updated, `cancelled` `Appointment`.

        Raises:
            NotFoundError: If no appointment has that UUID.
            PermissionDeniedError: If the caller is a patient who doesn't
                own this appointment.
            ConflictError: If the appointment is already in a terminal or
                checked-in state.
        """
        appointment = self._get_or_404(appointment_uuid)
        ensure_owner(
            current_user=current_user,
            resource_owner_user_id=appointment.patient.user_id,
            resource_type="appointment",
            resource_id=appointment.id,
        )
        if appointment.status not in _CANCELLABLE_STATUSES:
            raise ConflictError(f"Cannot cancel an appointment with status '{appointment.status.value}'")

        appointment.status = AppointmentStatus.cancelled
        appointment.cancellation_reason = payload.cancellation_reason
        self._notify(
            user_id=appointment.doctor.user_id,
            notification_type=NotificationType.appointment_cancelled,
            title="Appointment cancelled",
            message=f"{appointment.patient.user.full_name} cancelled their {appointment.scheduled_at:%b %d, %Y at %H:%M} appointment.",
            appointment_id=appointment.id,
        )
        self._appointments.db.commit()
        logger.info("appointment_cancelled", appointment_id=appointment.id, cancelled_by=current_user.id)
        return appointment

    def update_status(
        self, appointment_uuid: uuid_pkg.UUID, payload: AppointmentStatusUpdateRequest, *, current_user: User
    ) -> Appointment:
        """Transition an appointment's status (the assigned doctor, own appointments only).

        Args:
            appointment_uuid: The appointment's public UUID.
            payload: The target status (+ optional reason for
                cancelled/no_show).
            current_user: The authenticated doctor.

        Returns:
            The updated `Appointment`.

        Raises:
            NotFoundError: If no appointment has that UUID.
            PermissionDeniedError: If the caller isn't the assigned doctor.
            ConflictError: If `payload.status` isn't a valid transition
                from the appointment's current status.
        """
        appointment = self._get_or_404(appointment_uuid)
        ensure_owner(
            current_user=current_user,
            resource_owner_user_id=appointment.doctor.user_id,
            resource_type="appointment",
            resource_id=appointment.id,
        )

        allowed = _DOCTOR_ALLOWED_TRANSITIONS.get(appointment.status, set())
        if payload.status not in allowed:
            raise ConflictError(
                f"Cannot transition appointment from '{appointment.status.value}' to '{payload.status.value}'"
            )

        appointment.status = payload.status
        if payload.status in (AppointmentStatus.cancelled, AppointmentStatus.no_show) and payload.cancellation_reason:
            appointment.cancellation_reason = payload.cancellation_reason
        self._appointments.db.commit()
        logger.info(
            "appointment_status_updated",
            appointment_id=appointment.id,
            new_status=payload.status.value,
            updated_by=current_user.id,
        )
        return appointment

    def add_consultation_notes(
        self, appointment_uuid: uuid_pkg.UUID, payload: ConsultationNotesUpdateRequest, *, current_user: User
    ) -> Appointment:
        """Attach/replace consultation notes (the assigned doctor, own appointments only).

        Raises:
            NotFoundError: If no appointment has that UUID.
            PermissionDeniedError: If the caller isn't the assigned doctor.
        """
        appointment = self._get_or_404(appointment_uuid)
        ensure_owner(
            current_user=current_user,
            resource_owner_user_id=appointment.doctor.user_id,
            resource_type="appointment",
            resource_id=appointment.id,
        )
        appointment.consultation_notes = payload.consultation_notes
        self._appointments.db.commit()
        logger.info("appointment_consultation_notes_updated", appointment_id=appointment.id, doctor_user_id=current_user.id)
        return appointment

    def reschedule(self, appointment_uuid: uuid_pkg.UUID, payload: AppointmentRescheduleRequest) -> Appointment:
        """Move an appointment to a new time (admin-only).

        Args:
            appointment_uuid: The appointment's public UUID.
            payload: New `scheduled_at`, and optionally a new
                `duration_minutes` (kept unchanged if omitted).

        Returns:
            The updated appointment, now in `rescheduled` status.

        Raises:
            NotFoundError: If no appointment has that UUID.
            ConflictError: If the appointment is already terminal, or the
                new slot conflicts with another appointment.
            ValidationError: If the new slot is invalid (past, inactive
                doctor/patient, outside availability).
        """
        appointment = self._get_or_404(appointment_uuid)
        if appointment.status in _TERMINAL_STATUSES:
            raise ConflictError(f"Cannot reschedule an appointment with status '{appointment.status.value}'")

        duration_minutes = payload.duration_minutes or appointment.duration_minutes
        normalized_start = self._validate_slot(
            doctor_profile=appointment.doctor,
            patient_profile=appointment.patient,
            scheduled_at=payload.scheduled_at,
            duration_minutes=duration_minutes,
            exclude_appointment_id=appointment.id,
        )

        appointment.scheduled_at = normalized_start
        appointment.duration_minutes = duration_minutes
        appointment.status = AppointmentStatus.rescheduled
        self._appointments.db.commit()
        logger.info("appointment_rescheduled", appointment_id=appointment.id, scheduled_at=normalized_start.isoformat())
        return appointment

    def assign_doctor(
        self, appointment_uuid: uuid_pkg.UUID, payload: AppointmentAssignDoctorRequest
    ) -> Appointment:
        """Reassign an appointment to a different doctor, same time slot (admin-only).

        Args:
            appointment_uuid: The appointment's public UUID.
            payload: The new doctor's public UUID.

        Returns:
            The updated appointment.

        Raises:
            NotFoundError: If no appointment or doctor has that UUID.
            ConflictError: If the appointment is already terminal, or the
                new doctor has a blocking appointment at this same time.
            ValidationError: If the new doctor is inactive or doesn't work
                this slot.
        """
        appointment = self._get_or_404(appointment_uuid)
        if appointment.status in _TERMINAL_STATUSES:
            raise ConflictError(f"Cannot reassign a doctor on an appointment with status '{appointment.status.value}'")

        new_doctor = self._doctors.get_by_uuid(payload.doctor_id)
        if new_doctor is None:
            raise NotFoundError("Doctor not found")

        normalized_start = self._validate_slot(
            doctor_profile=new_doctor,
            patient_profile=appointment.patient,
            scheduled_at=appointment.scheduled_at,
            duration_minutes=appointment.duration_minutes,
            exclude_appointment_id=appointment.id,
        )

        appointment.doctor_id = new_doctor.id
        appointment.doctor = new_doctor
        appointment.scheduled_at = normalized_start
        self._appointments.db.commit()
        logger.info("appointment_doctor_reassigned", appointment_id=appointment.id, new_doctor_id=new_doctor.id)
        return appointment

    def _get_or_404(self, appointment_uuid: uuid_pkg.UUID) -> Appointment:
        appointment = self._appointments.get_by_uuid(appointment_uuid)
        if appointment is None:
            raise NotFoundError("Appointment not found")
        return appointment

    def _notify(
        self, *, user_id: int, notification_type: NotificationType, title: str, message: str, appointment_id: int
    ) -> None:
        """Best-effort notification (Module 17) — a no-op if no
        `NotificationRepository` was wired in (see `__init__`'s docstring),
        so notification delivery is additive and never blocks booking."""
        if self._notifications is None:
            return
        self._notifications.create(
            Notification(
                user_id=user_id,
                type=notification_type,
                title=title,
                message=message,
                related_appointment_id=appointment_id,
            )
        )
