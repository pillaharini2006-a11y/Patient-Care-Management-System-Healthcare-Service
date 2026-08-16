"""Medical report + surgery history DTOs (Module 15).

File attachment (`file_id`) is nullable on both and left unset here — the
File Upload module (19) adds attaching an existing report/surgery record
to an uploaded file; report/surgery *creation* doesn't depend on it.
"""

from __future__ import annotations

import uuid as uuid_pkg
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import ReportType
from app.models.reports import MedicalReport, SurgeryHistory


class MedicalReportCreateRequest(BaseModel):
    patient_id: uuid_pkg.UUID
    report_type: ReportType
    report_name: str = Field(min_length=1, max_length=255)
    report_date: date
    summary: str | None = None


class MedicalReportUpdateRequest(BaseModel):
    report_type: ReportType | None = None
    report_name: str | None = Field(default=None, min_length=1, max_length=255)
    report_date: date | None = None
    summary: str | None = None


class MedicalReportOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid_pkg.UUID
    patient_id: uuid_pkg.UUID
    patient_name: str
    doctor_name: str | None
    report_type: ReportType
    report_name: str
    report_date: date
    summary: str | None
    created_at: datetime

    @classmethod
    def from_model(cls, report: MedicalReport) -> "MedicalReportOut":
        return cls(
            id=report.uuid,
            patient_id=report.patient.uuid,
            patient_name=report.patient.user.full_name,
            doctor_name=report.doctor.user.full_name if report.doctor else None,
            report_type=report.report_type,
            report_name=report.report_name,
            report_date=report.report_date,
            summary=report.summary,
            created_at=report.created_at,
        )


class SurgeryHistoryCreateRequest(BaseModel):
    patient_id: uuid_pkg.UUID
    surgery_name: str = Field(min_length=1, max_length=255)
    surgery_date: date
    hospital_name: str | None = Field(default=None, max_length=200)
    surgeon_notes: str | None = None
    complications: str | None = None


class SurgeryHistoryUpdateRequest(BaseModel):
    surgery_name: str | None = Field(default=None, min_length=1, max_length=255)
    surgery_date: date | None = None
    hospital_name: str | None = Field(default=None, max_length=200)
    surgeon_notes: str | None = None
    complications: str | None = None


class SurgeryHistoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid_pkg.UUID
    patient_id: uuid_pkg.UUID
    patient_name: str
    doctor_name: str | None
    surgery_name: str
    surgery_date: date
    hospital_name: str | None
    surgeon_notes: str | None
    complications: str | None
    created_at: datetime

    @classmethod
    def from_model(cls, surgery: SurgeryHistory) -> "SurgeryHistoryOut":
        return cls(
            id=surgery.uuid,
            patient_id=surgery.patient.uuid,
            patient_name=surgery.patient.user.full_name,
            doctor_name=surgery.doctor.user.full_name if surgery.doctor else None,
            surgery_name=surgery.surgery_name,
            surgery_date=surgery.surgery_date,
            hospital_name=surgery.hospital_name,
            surgeon_notes=surgery.surgeon_notes,
            complications=surgery.complications,
            created_at=surgery.created_at,
        )
