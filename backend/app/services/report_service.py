"""Medical report + surgery history business logic (Module 15).

Doctor can create, read, and update reports/surgeries for treated patients.
Patient has read-only access to own reports/surgeries.
Admin has no access to medical reports.
"""

from __future__ import annotations

import uuid as uuid_pkg

from app.core.exceptions import NotFoundError, PermissionDeniedError
from app.core.logging import get_logger
from app.models.enums import UserRole
from app.models.reports import MedicalReport, SurgeryHistory
from app.models.user import User
from app.repositories.appointment_repository import AppointmentRepository
from app.repositories.doctor_repository import DoctorRepository
from app.repositories.patient_repository import PatientRepository
from app.repositories.report_repository import MedicalReportRepository, SurgeryHistoryRepository
from app.schemas.report import (
    MedicalReportCreateRequest,
    MedicalReportUpdateRequest,
    SurgeryHistoryCreateRequest,
    SurgeryHistoryUpdateRequest,
)

logger = get_logger(__name__)


class ReportService:
    def __init__(
        self,
        *,
        report_repository: MedicalReportRepository,
        surgery_repository: SurgeryHistoryRepository,
        patient_repository: PatientRepository,
        doctor_repository: DoctorRepository,
        appointment_repository: AppointmentRepository,
    ) -> None:
        self._reports = report_repository
        self._surgeries = surgery_repository
        self._patients = patient_repository
        self._doctors = doctor_repository
        self._appointments = appointment_repository

    def _resolve_patient(self, patient_uuid: uuid_pkg.UUID, *, current_user: User) -> tuple[int, int | None]:
        """Resolve target patient id + acting doctor id."""
        if current_user.role == UserRole.admin:
            raise PermissionDeniedError("Administrators do not have access to medical reports")

        patient_profile = self._patients.get_by_uuid(patient_uuid)
        if patient_profile is None:
            raise NotFoundError("Patient not found")

        doctor_profile = self._doctors.get_by_user_id(current_user.id)
        if doctor_profile is None:
            raise NotFoundError("Doctor profile not found")
        if not self._appointments.doctor_has_treated_patient(doctor_id=doctor_profile.id, patient_id=patient_profile.id):
            raise PermissionDeniedError("You may only act on patients you have treated")
        return patient_profile.id, doctor_profile.id

    # --- medical reports -------------------------------------------------

    def create_report(self, payload: MedicalReportCreateRequest, *, current_user: User) -> MedicalReport:
        patient_id, doctor_id = self._resolve_patient(payload.patient_id, current_user=current_user)
        report = MedicalReport(
            patient_id=patient_id,
            doctor_id=doctor_id,
            report_type=payload.report_type,
            report_name=payload.report_name,
            report_date=payload.report_date,
            summary=payload.summary,
        )
        created = self._reports.create(report)
        self._reports.db.commit()
        logger.info("medical_report_created", report_id=created.id, patient_id=patient_id)
        return created

    def update_report(
        self, report_uuid: uuid_pkg.UUID, payload: MedicalReportUpdateRequest, *, current_user: User
    ) -> MedicalReport:
        if current_user.role != UserRole.doctor:
            raise PermissionDeniedError("Only doctors can update medical reports")

        report = self._reports.get_by_uuid(report_uuid)
        if report is None:
            raise NotFoundError("Medical report not found")

        doctor_profile = self._doctors.get_by_user_id(current_user.id)
        if doctor_profile is None or not self._appointments.doctor_has_treated_patient(
            doctor_id=doctor_profile.id, patient_id=report.patient_id
        ):
            raise PermissionDeniedError("You may only update reports for patients you have treated")

        if payload.report_type is not None:
            report.report_type = payload.report_type
        if payload.report_name is not None:
            report.report_name = payload.report_name
        if payload.report_date is not None:
            report.report_date = payload.report_date
        if payload.summary is not None:
            report.summary = payload.summary

        self._reports.db.commit()
        self._reports.db.refresh(report)
        logger.info("medical_report_updated", report_id=report.id)
        return report

    def list_my_reports(self, *, current_user: User, limit: int, offset: int) -> tuple[list[MedicalReport], int]:
        patient_profile = self._patients.get_by_user_id(current_user.id)
        if patient_profile is None:
            raise NotFoundError("Patient profile not found")
        return self._reports.list_by_patient(patient_id=patient_profile.id, limit=limit, offset=offset)

    def list_patient_reports(
        self, patient_uuid: uuid_pkg.UUID, *, current_user: User, limit: int, offset: int
    ) -> tuple[list[MedicalReport], int]:
        patient_id, _ = self._resolve_patient(patient_uuid, current_user=current_user)
        return self._reports.list_by_patient(patient_id=patient_id, limit=limit, offset=offset)

    # --- surgery history ---------------------------------------------------

    def create_surgery_record(self, payload: SurgeryHistoryCreateRequest, *, current_user: User) -> SurgeryHistory:
        patient_id, doctor_id = self._resolve_patient(payload.patient_id, current_user=current_user)
        surgery = SurgeryHistory(
            patient_id=patient_id,
            doctor_id=doctor_id,
            surgery_name=payload.surgery_name,
            surgery_date=payload.surgery_date,
            hospital_name=payload.hospital_name,
            surgeon_notes=payload.surgeon_notes,
            complications=payload.complications,
        )
        created = self._surgeries.create(surgery)
        self._surgeries.db.commit()
        logger.info("surgery_history_created", surgery_id=created.id, patient_id=patient_id)
        return created

    def update_surgery_record(
        self, surgery_uuid: uuid_pkg.UUID, payload: SurgeryHistoryUpdateRequest, *, current_user: User
    ) -> SurgeryHistory:
        if current_user.role != UserRole.doctor:
            raise PermissionDeniedError("Only doctors can update surgery records")

        surgery = self._surgeries.get_by_uuid(surgery_uuid)
        if surgery is None:
            raise NotFoundError("Surgery record not found")

        doctor_profile = self._doctors.get_by_user_id(current_user.id)
        if doctor_profile is None or not self._appointments.doctor_has_treated_patient(
            doctor_id=doctor_profile.id, patient_id=surgery.patient_id
        ):
            raise PermissionDeniedError("You may only update surgery records for patients you have treated")

        if payload.surgery_name is not None:
            surgery.surgery_name = payload.surgery_name
        if payload.surgery_date is not None:
            surgery.surgery_date = payload.surgery_date
        if payload.hospital_name is not None:
            surgery.hospital_name = payload.hospital_name
        if payload.surgeon_notes is not None:
            surgery.surgeon_notes = payload.surgeon_notes
        if payload.complications is not None:
            surgery.complications = payload.complications

        self._surgeries.db.commit()
        self._surgeries.db.refresh(surgery)
        logger.info("surgery_history_updated", surgery_id=surgery.id)
        return surgery

    def list_my_surgeries(self, *, current_user: User, limit: int, offset: int) -> tuple[list[SurgeryHistory], int]:
        patient_profile = self._patients.get_by_user_id(current_user.id)
        if patient_profile is None:
            raise NotFoundError("Patient profile not found")
        return self._surgeries.list_by_patient(patient_id=patient_profile.id, limit=limit, offset=offset)

    def delete_report(self, report_uuid: uuid_pkg.UUID, *, current_user: User) -> None:
        if current_user.role != UserRole.doctor:
            raise PermissionDeniedError("Only doctors can delete medical reports")

        report = self._reports.get_by_uuid(report_uuid)
        if report is None:
            raise NotFoundError("Medical report not found")

        doctor_profile = self._doctors.get_by_user_id(current_user.id)
        if doctor_profile is None or not self._appointments.doctor_has_treated_patient(
            doctor_id=doctor_profile.id, patient_id=report.patient_id
        ):
            raise PermissionDeniedError("You may only delete reports for patients you have treated")

        self._reports.delete(report)
        self._reports.db.commit()
        logger.info("medical_report_deleted", report_id=report.id)

    def list_patient_surgeries(
        self, patient_uuid: uuid_pkg.UUID, *, current_user: User, limit: int, offset: int
    ) -> tuple[list[SurgeryHistory], int]:
        patient_id, _ = self._resolve_patient(patient_uuid, current_user=current_user)
        return self._surgeries.list_by_patient(patient_id=patient_id, limit=limit, offset=offset)

    def delete_surgery_record(self, surgery_uuid: uuid_pkg.UUID, *, current_user: User) -> None:
        if current_user.role != UserRole.doctor:
            raise PermissionDeniedError("Only doctors can delete surgery records")

        surgery = self._surgeries.get_by_uuid(surgery_uuid)
        if surgery is None:
            raise NotFoundError("Surgery record not found")

        doctor_profile = self._doctors.get_by_user_id(current_user.id)
        if doctor_profile is None or not self._appointments.doctor_has_treated_patient(
            doctor_id=doctor_profile.id, patient_id=surgery.patient_id
        ):
            raise PermissionDeniedError("You may only delete surgery records for patients you have treated")

        self._surgeries.delete(surgery)
        self._surgeries.db.commit()
        logger.info("surgery_history_deleted", surgery_id=surgery.id)

