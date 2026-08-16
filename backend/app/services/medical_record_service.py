"""Medical record business logic (Module 12).

Authorization: a doctor may create/update a record for a patient only if
`AppointmentRepository.doctor_has_treated_patient` confirms a real
appointment connects them (docs/AUTHORIZATION_GUIDE.md §4 relationship
pattern — established by `AppointmentService`, reused here rather than
re-implemented). Admin bypasses every check. A patient may only ever read
their own records (`ensure_owner` via `record.patient.user_id`).
"""

from __future__ import annotations

import uuid as uuid_pkg

from app.core.authorization import ensure_owner
from app.core.exceptions import NotFoundError, PermissionDeniedError
from app.core.logging import get_logger
from app.models.enums import UserRole
from app.models.medical_record import Diagnosis, MedicalRecord
from app.models.user import User
from app.repositories.appointment_repository import AppointmentRepository
from app.repositories.doctor_repository import DoctorRepository
from app.repositories.medical_record_repository import DiagnosisRepository, MedicalRecordRepository
from app.repositories.patient_repository import PatientRepository
from app.schemas.medical_record import DiagnosisCreateRequest, MedicalRecordCreateRequest, MedicalRecordUpdateRequest

logger = get_logger(__name__)


class MedicalRecordService:
    def __init__(
        self,
        *,
        record_repository: MedicalRecordRepository,
        diagnosis_repository: DiagnosisRepository,
        patient_repository: PatientRepository,
        doctor_repository: DoctorRepository,
        appointment_repository: AppointmentRepository,
    ) -> None:
        self._records = record_repository
        self._diagnoses = diagnosis_repository
        self._patients = patient_repository
        self._doctors = doctor_repository
        self._appointments = appointment_repository

    def _require_treating_doctor(self, *, current_user: User) -> tuple[int, object]:
        """Resolve the caller's doctor profile. Raises NotFoundError if none."""
        doctor_profile = self._doctors.get_by_user_id(current_user.id)
        if doctor_profile is None:
            raise NotFoundError("Doctor profile not found")
        return doctor_profile.id, doctor_profile

    def create_record(self, payload: MedicalRecordCreateRequest, *, current_user: User) -> MedicalRecord:
        doctor_id, doctor_profile = self._require_treating_doctor(current_user=current_user)

        patient_profile = self._patients.get_by_uuid(payload.patient_id)
        if patient_profile is None:
            raise NotFoundError("Patient not found")

        if not self._appointments.doctor_has_treated_patient(doctor_id=doctor_id, patient_id=patient_profile.id):
            logger.warning(
                "object_level_authorization_denied",
                reason="doctor_has_no_appointment_with_patient",
                doctor_id=doctor_id,
                patient_id=patient_profile.id,
            )
            raise PermissionDeniedError("You may only create records for patients you have treated")

        appointment_id = None
        if payload.appointment_id is not None:
            appointment_id = self._records.resolve_appointment_id(payload.appointment_id)
            if appointment_id is None:
                raise NotFoundError("Appointment not found")

        record = MedicalRecord(
            patient_id=patient_profile.id,
            doctor_id=doctor_id,
            appointment_id=appointment_id,
            visit_date=payload.visit_date,
            chief_complaint=payload.chief_complaint,
            notes=payload.notes,
            created_by=current_user.id,
        )
        record.patient = patient_profile
        record.doctor = doctor_profile
        created = self._records.create(record)
        self._records.db.commit()
        logger.info("medical_record_created", record_id=created.id, doctor_id=doctor_id, patient_id=patient_profile.id)
        return self._get_or_404(created.uuid)

    def get_record(self, record_uuid: uuid_pkg.UUID, *, current_user: User) -> MedicalRecord:
        record = self._get_or_404(record_uuid)
        if current_user.role == UserRole.doctor:
            doctor_profile = self._doctors.get_by_user_id(current_user.id)
            treated = doctor_profile is not None and self._appointments.doctor_has_treated_patient(
                doctor_id=doctor_profile.id, patient_id=record.patient_id
            )
            if not treated:
                logger.warning(
                    "object_level_authorization_denied",
                    resource_type="medical_record",
                    resource_id=record.id,
                    user_id=current_user.id,
                )
                raise PermissionDeniedError("You do not have permission to access this medical_record")
            return record

        ensure_owner(
            current_user=current_user,
            resource_owner_user_id=record.patient.user_id,
            resource_type="medical_record",
            resource_id=record.id,
        )
        return record

    def list_my_records_as_patient(self, *, current_user: User, limit: int, offset: int) -> tuple[list[MedicalRecord], int]:
        patient_profile = self._patients.get_by_user_id(current_user.id)
        if patient_profile is None:
            raise NotFoundError("Patient profile not found")
        return self._records.list_by_patient(patient_id=patient_profile.id, limit=limit, offset=offset)

    def list_patient_records_as_doctor(
        self, patient_uuid: uuid_pkg.UUID, *, current_user: User, limit: int, offset: int
    ) -> tuple[list[MedicalRecord], int]:
        patient_profile = self._patients.get_by_uuid(patient_uuid)
        if patient_profile is None:
            raise NotFoundError("Patient not found")

        if current_user.role == UserRole.admin:
            return self._records.list_by_patient(patient_id=patient_profile.id, limit=limit, offset=offset)

        doctor_id, _ = self._require_treating_doctor(current_user=current_user)
        if not self._appointments.doctor_has_treated_patient(doctor_id=doctor_id, patient_id=patient_profile.id):
            raise PermissionDeniedError("You may only view records for patients you have treated")
        return self._records.list_by_doctor_for_patient(
            doctor_id=doctor_id, patient_id=patient_profile.id, limit=limit, offset=offset
        )

    def update_record(
        self, record_uuid: uuid_pkg.UUID, payload: MedicalRecordUpdateRequest, *, current_user: User
    ) -> MedicalRecord:
        record = self._get_or_404(record_uuid)
        self._ensure_authoring_doctor(record, current_user=current_user)

        updates = payload.model_dump(exclude_unset=True)
        for field, value in updates.items():
            setattr(record, field, value)
        record.updated_by = current_user.id
        self._records.db.commit()
        logger.info("medical_record_updated", record_id=record.id, fields=list(updates.keys()))
        return record

    def add_diagnosis(
        self, record_uuid: uuid_pkg.UUID, payload: DiagnosisCreateRequest, *, current_user: User
    ) -> Diagnosis:
        record = self._get_or_404(record_uuid)
        self._ensure_authoring_doctor(record, current_user=current_user)

        diagnosis = Diagnosis(
            medical_record_id=record.id,
            diagnosis_code=payload.diagnosis_code,
            diagnosis_name=payload.diagnosis_name,
            description=payload.description,
            severity=payload.severity,
            status=payload.status,
            diagnosed_date=payload.diagnosed_date,
        )
        created = self._diagnoses.create(diagnosis)
        self._diagnoses.db.commit()
        logger.info("diagnosis_added", record_id=record.id, diagnosis_id=created.id)
        return created

    def _ensure_authoring_doctor(self, record: MedicalRecord, *, current_user: User) -> None:
        if current_user.role == UserRole.admin:
            return
        doctor_profile = self._doctors.get_by_user_id(current_user.id)
        if doctor_profile is None or doctor_profile.id != record.doctor_id:
            logger.warning(
                "object_level_authorization_denied",
                resource_type="medical_record",
                resource_id=record.id,
                user_id=current_user.id,
            )
            raise PermissionDeniedError("Only the authoring doctor may modify this medical_record")

    def _get_or_404(self, record_uuid: uuid_pkg.UUID) -> MedicalRecord:
        record = self._records.get_by_uuid(record_uuid)
        if record is None:
            raise NotFoundError("Medical record not found")
        return record
