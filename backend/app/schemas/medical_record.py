"""Medical record + diagnosis DTOs (Module 12).

`MedicalRecordOut` (doctor/admin) vs `MedicalRecordPatientView` (patient)
mirrors the split `AppointmentOut`/`AppointmentPatientView` already
established in Module 11: `notes` (clinician-authored) is doctor/admin-only.
`patient_id`/`doctor_id` on the create request are never accepted from the
body directly as internal ids — `doctor_id` is always server-derived from
`current_user`; `patient_id` is the patient's public UUID, resolved to an
internal id in the service.
"""

from __future__ import annotations

import uuid as uuid_pkg
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import DiagnosisSeverity, DiagnosisStatus
from app.models.medical_record import Diagnosis, MedicalRecord


class DiagnosisOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid_pkg.UUID
    diagnosis_code: str | None
    diagnosis_name: str
    description: str | None
    severity: DiagnosisSeverity | None
    status: DiagnosisStatus
    diagnosed_date: date
    created_at: datetime

    @classmethod
    def from_model(cls, diagnosis: Diagnosis) -> "DiagnosisOut":
        return cls(
            id=diagnosis.uuid,
            diagnosis_code=diagnosis.diagnosis_code,
            diagnosis_name=diagnosis.diagnosis_name,
            description=diagnosis.description,
            severity=diagnosis.severity,
            status=diagnosis.status,
            diagnosed_date=diagnosis.diagnosed_date,
            created_at=diagnosis.created_at,
        )


class DiagnosisCreateRequest(BaseModel):
    diagnosis_code: str | None = Field(default=None, max_length=20)
    diagnosis_name: str = Field(min_length=1, max_length=255)
    description: str | None = None
    severity: DiagnosisSeverity | None = None
    status: DiagnosisStatus = DiagnosisStatus.active
    diagnosed_date: date


class MedicalRecordCreateRequest(BaseModel):
    """Doctor-authored payload — `doctor_id` is always the caller, never client-supplied."""

    patient_id: uuid_pkg.UUID
    appointment_id: uuid_pkg.UUID | None = None
    visit_date: datetime
    chief_complaint: str | None = Field(default=None, max_length=500)
    notes: str | None = None


class MedicalRecordUpdateRequest(BaseModel):
    """Partial update — authoring doctor only."""

    chief_complaint: str | None = Field(default=None, max_length=500)
    notes: str | None = None


class MedicalRecordPatientView(BaseModel):
    """The patient's own view — no clinician-authored `notes`."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid_pkg.UUID
    doctor_id: uuid_pkg.UUID
    doctor_name: str
    appointment_id: uuid_pkg.UUID | None
    visit_date: datetime
    chief_complaint: str | None
    diagnoses: list[DiagnosisOut]
    created_at: datetime

    @classmethod
    def from_model(cls, record: MedicalRecord) -> "MedicalRecordPatientView":
        return cls(
            id=record.uuid,
            doctor_id=record.doctor.uuid,
            doctor_name=record.doctor.user.full_name,
            appointment_id=record.appointment.uuid if record.appointment else None,
            visit_date=record.visit_date,
            chief_complaint=record.chief_complaint,
            diagnoses=[DiagnosisOut.from_model(d) for d in record.diagnoses],
            created_at=record.created_at,
        )


class MedicalRecordOut(BaseModel):
    """Full detail — doctor's own authored records, or an admin's view of any."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid_pkg.UUID
    patient_id: uuid_pkg.UUID
    patient_name: str
    doctor_id: uuid_pkg.UUID
    doctor_name: str
    appointment_id: uuid_pkg.UUID | None
    visit_date: datetime
    chief_complaint: str | None
    notes: str | None
    diagnoses: list[DiagnosisOut]
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_model(cls, record: MedicalRecord) -> "MedicalRecordOut":
        return cls(
            id=record.uuid,
            patient_id=record.patient.uuid,
            patient_name=record.patient.user.full_name,
            doctor_id=record.doctor.uuid,
            doctor_name=record.doctor.user.full_name,
            appointment_id=record.appointment.uuid if record.appointment else None,
            visit_date=record.visit_date,
            chief_complaint=record.chief_complaint,
            notes=record.notes,
            diagnoses=[DiagnosisOut.from_model(d) for d in record.diagnoses],
            created_at=record.created_at,
            updated_at=record.updated_at,
        )
