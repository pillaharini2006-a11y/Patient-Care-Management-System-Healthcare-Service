"""Appointment-facing DTOs (BACKEND_ARCHITECTURE.md §9, Module 11).

Two response shapes, mirroring the doctor/patient split
`BACKEND_ARCHITECTURE.md` §9 documents for `MedicalRecordOut`/
`MedicalRecordPatientView`:

- `AppointmentOut` — the doctor/admin view, includes `consultation_notes`
  (clinician-authored, not client-supplied on any request schema).
- `AppointmentPatientView` — the patient's own view, everything except
  `consultation_notes`.

Request schemas never accept `patient_id`/`doctor_id` as internal ids or
`status`/`created_at` directly from the body — `patient_id` when the caller
*is* the patient is always server-derived from `current_user`
(BACKEND_ARCHITECTURE.md §9's "Request — Create" rule).
"""

from __future__ import annotations

import uuid as uuid_pkg
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models.appointment import Appointment
from app.models.enums import AppointmentStatus, AppointmentType


class AppointmentBookRequest(BaseModel):
    """Patient self-service booking payload — `patient_id` is never accepted here."""

    doctor_id: uuid_pkg.UUID
    scheduled_at: datetime
    duration_minutes: int = Field(default=30, ge=5, le=180)
    appointment_type: AppointmentType = AppointmentType.regular
    reason: str | None = Field(default=None, max_length=500)


class AdminAppointmentBookRequest(AppointmentBookRequest):
    """Admin-driven booking on behalf of any patient — extends the self-service payload."""

    patient_id: uuid_pkg.UUID


class AppointmentStatusUpdateRequest(BaseModel):
    """Doctor-driven status transition (own appointments only)."""

    status: AppointmentStatus
    cancellation_reason: str | None = Field(default=None, max_length=500)


class AppointmentCancelRequest(BaseModel):
    """Patient/admin cancellation payload."""

    cancellation_reason: str | None = Field(default=None, max_length=500)


class AppointmentRescheduleRequest(BaseModel):
    """Admin-only time-slot change."""

    scheduled_at: datetime
    duration_minutes: int | None = Field(default=None, ge=5, le=180)


class AppointmentAssignDoctorRequest(BaseModel):
    """Admin-only doctor reassignment."""

    doctor_id: uuid_pkg.UUID


class ConsultationNotesUpdateRequest(BaseModel):
    """Doctor-authored consultation notes (own appointments only)."""

    consultation_notes: str = Field(min_length=1)


class AppointmentPatientView(BaseModel):
    """The patient's own view of an appointment — no `consultation_notes`."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid_pkg.UUID
    doctor_id: uuid_pkg.UUID
    doctor_name: str
    specialization: str
    appointment_type: AppointmentType
    scheduled_at: datetime
    duration_minutes: int
    status: AppointmentStatus
    reason: str | None
    cancellation_reason: str | None
    created_at: datetime

    @classmethod
    def from_model(cls, appointment: Appointment) -> "AppointmentPatientView":
        """Build a patient-safe view from a loaded `Appointment` (`.doctor.user` populated).

        Args:
            appointment: An `Appointment` ORM instance whose `.doctor`
                relationship (and its `.user`) is already loaded.

        Returns:
            The corresponding patient-facing DTO.
        """
        return cls(
            id=appointment.uuid,
            doctor_id=appointment.doctor.uuid,
            doctor_name=appointment.doctor.user.full_name,
            specialization=appointment.doctor.specialization,
            appointment_type=appointment.appointment_type,
            scheduled_at=appointment.scheduled_at,
            duration_minutes=appointment.duration_minutes,
            status=appointment.status,
            reason=appointment.reason,
            cancellation_reason=appointment.cancellation_reason,
            created_at=appointment.created_at,
        )


class AppointmentOut(BaseModel):
    """Full appointment detail — doctor's own view, or an admin's view of any appointment."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid_pkg.UUID
    patient_id: uuid_pkg.UUID
    patient_name: str
    doctor_id: uuid_pkg.UUID
    doctor_name: str
    specialization: str
    appointment_type: AppointmentType
    scheduled_at: datetime
    duration_minutes: int
    status: AppointmentStatus
    reason: str | None
    cancellation_reason: str | None
    consultation_notes: str | None
    created_at: datetime

    @classmethod
    def from_model(cls, appointment: Appointment) -> "AppointmentOut":
        """Build an `AppointmentOut` from a loaded `Appointment` (`.patient`/`.doctor` populated).

        Args:
            appointment: An `Appointment` ORM instance whose `.patient` and
                `.doctor` relationships (and their `.user`s) are already
                loaded.

        Returns:
            The corresponding full-detail DTO.
        """
        return cls(
            id=appointment.uuid,
            patient_id=appointment.patient.uuid,
            patient_name=appointment.patient.user.full_name,
            doctor_id=appointment.doctor.uuid,
            doctor_name=appointment.doctor.user.full_name,
            specialization=appointment.doctor.specialization,
            appointment_type=appointment.appointment_type,
            scheduled_at=appointment.scheduled_at,
            duration_minutes=appointment.duration_minutes,
            status=appointment.status,
            reason=appointment.reason,
            cancellation_reason=appointment.cancellation_reason,
            consultation_notes=appointment.consultation_notes,
            created_at=appointment.created_at,
        )
