"""Prescription DTOs (Module 13).

One response shape (`PrescriptionOut`) for every role — unlike appointments/
medical records, nothing on a prescription is doctor-only-sensitive (it's
literally what the patient is meant to take); patients, the prescribing
doctor, and admins all see the same fields.
"""

from __future__ import annotations

import uuid as uuid_pkg
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models.medical_record import Prescription, PrescriptionItem


class PrescriptionItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    medicine_name: str
    dosage: str
    frequency: str
    route: str | None
    duration_days: int | None
    timing: str | None = None
    instructions: str | None

    @classmethod
    def from_model(cls, item: PrescriptionItem) -> "PrescriptionItemOut":
        return cls(
            medicine_name=item.medicine_name,
            dosage=item.dosage,
            frequency=item.frequency,
            route=item.route,
            duration_days=item.duration_days,
            timing=getattr(item, "timing", None),
            instructions=item.instructions,
        )


class PrescriptionItemCreateRequest(BaseModel):
    medicine_name: str = Field(min_length=1, max_length=200)
    dosage: str = Field(min_length=1, max_length=100)
    frequency: str = Field(min_length=1, max_length=100)
    route: str | None = Field(default=None, max_length=50)
    duration_days: int | None = Field(default=None, gt=0)
    timing: str | None = Field(default=None, max_length=100)
    instructions: str | None = None


class PrescriptionCreateRequest(BaseModel):
    """Doctor-authored payload — either `medical_record_id` or `patient_id` can be specified."""

    medical_record_id: uuid_pkg.UUID | None = None
    patient_id: uuid_pkg.UUID | None = None
    diagnosis_id: uuid_pkg.UUID | None = None
    prescribed_date: date
    notes: str | None = None
    items: list[PrescriptionItemCreateRequest] = Field(min_length=1)


class PrescriptionUpdateRequest(BaseModel):
    prescribed_date: date | None = None
    notes: str | None = None
    items: list[PrescriptionItemCreateRequest] | None = None


class PrescriptionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid_pkg.UUID
    medical_record_id: uuid_pkg.UUID
    patient_id: uuid_pkg.UUID
    patient_name: str
    doctor_id: uuid_pkg.UUID
    doctor_name: str
    prescribed_date: date
    notes: str | None
    items: list[PrescriptionItemOut]
    created_at: datetime

    @classmethod
    def from_model(cls, prescription: Prescription) -> "PrescriptionOut":
        return cls(
            id=prescription.uuid,
            medical_record_id=prescription.medical_record.uuid,
            patient_id=prescription.patient.uuid,
            patient_name=prescription.patient.user.full_name,
            doctor_id=prescription.doctor.uuid,
            doctor_name=prescription.doctor.user.full_name,
            prescribed_date=prescription.prescribed_date,
            notes=prescription.notes,
            items=[PrescriptionItemOut.from_model(i) for i in prescription.items],
            created_at=prescription.created_at,
        )
