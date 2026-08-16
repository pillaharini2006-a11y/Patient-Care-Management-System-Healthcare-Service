"""Unit tests for MedicalRecordService — repositories mocked, no database required."""

from __future__ import annotations

import uuid as uuid_pkg
from datetime import date, datetime, timezone
from unittest.mock import MagicMock

import pytest

from app.core.exceptions import NotFoundError, PermissionDeniedError
from app.models.appointment import Appointment
from app.models.enums import DiagnosisStatus, UserRole
from app.models.medical_record import MedicalRecord
from app.models.profile import DoctorProfile, PatientProfile
from app.models.user import User
from app.schemas.medical_record import DiagnosisCreateRequest, MedicalRecordCreateRequest, MedicalRecordUpdateRequest
from app.services.medical_record_service import MedicalRecordService


def _user(*, id: int, role: UserRole) -> User:
    u = User(full_name="Test", username=f"u{id}", email=f"u{id}@x.com", hashed_password="x", role=role, is_active=True)
    u.id = id
    u.uuid = uuid_pkg.uuid4()
    return u


def _doctor_profile(*, id: int, user: User) -> DoctorProfile:
    p = DoctorProfile(user_id=user.id, specialization="Cardiology", license_number=f"LIC-{id}")
    p.id = id
    p.uuid = uuid_pkg.uuid4()
    p.user = user
    return p


def _patient_profile(*, id: int, user: User) -> PatientProfile:
    p = PatientProfile(user_id=user.id, date_of_birth=date(1990, 1, 1), gender="male")
    p.id = id
    p.uuid = uuid_pkg.uuid4()
    p.user = user
    return p


def _record(*, id: int, patient: PatientProfile, doctor: DoctorProfile) -> MedicalRecord:
    r = MedicalRecord(
        patient_id=patient.id,
        doctor_id=doctor.id,
        visit_date=datetime.now(timezone.utc),
        chief_complaint="Cough",
        notes="internal",
    )
    r.id = id
    r.uuid = uuid_pkg.uuid4()
    r.patient = patient
    r.doctor = doctor
    r.appointment = None
    r.diagnoses = []
    r.created_at = datetime.now(timezone.utc)
    r.updated_at = datetime.now(timezone.utc)
    return r


@pytest.fixture
def repos() -> dict[str, MagicMock]:
    mocks = {
        "records": MagicMock(),
        "diagnoses": MagicMock(),
        "patients": MagicMock(),
        "doctors": MagicMock(),
        "appointments": MagicMock(),
    }

    def _fake_create(instance):
        instance.id = 999
        return instance

    mocks["records"].create.side_effect = _fake_create
    mocks["diagnoses"].create.side_effect = _fake_create
    return mocks


@pytest.fixture
def service(repos: dict[str, MagicMock]) -> MedicalRecordService:
    return MedicalRecordService(
        record_repository=repos["records"],
        diagnosis_repository=repos["diagnoses"],
        patient_repository=repos["patients"],
        doctor_repository=repos["doctors"],
        appointment_repository=repos["appointments"],
    )


class TestCreateRecord:
    def test_creates_when_doctor_has_treated_patient(self, service, repos) -> None:
        doctor_user = _user(id=1, role=UserRole.doctor)
        doctor = _doctor_profile(id=1, user=doctor_user)
        patient_user = _user(id=2, role=UserRole.patient)
        patient = _patient_profile(id=1, user=patient_user)

        repos["doctors"].get_by_user_id.return_value = doctor
        repos["patients"].get_by_uuid.return_value = patient
        repos["appointments"].doctor_has_treated_patient.return_value = True
        created_record = _record(id=1, patient=patient, doctor=doctor)
        repos["records"].get_by_uuid.return_value = created_record

        payload = MedicalRecordCreateRequest(patient_id=patient.uuid, visit_date=datetime.now(timezone.utc))
        result = service.create_record(payload, current_user=doctor_user)

        assert result is created_record
        repos["records"].db.commit.assert_called_once()

    def test_rejects_when_doctor_never_treated_patient(self, service, repos) -> None:
        doctor_user = _user(id=1, role=UserRole.doctor)
        doctor = _doctor_profile(id=1, user=doctor_user)
        patient_user = _user(id=2, role=UserRole.patient)
        patient = _patient_profile(id=1, user=patient_user)

        repos["doctors"].get_by_user_id.return_value = doctor
        repos["patients"].get_by_uuid.return_value = patient
        repos["appointments"].doctor_has_treated_patient.return_value = False

        payload = MedicalRecordCreateRequest(patient_id=patient.uuid, visit_date=datetime.now(timezone.utc))
        with pytest.raises(PermissionDeniedError):
            service.create_record(payload, current_user=doctor_user)

    def test_raises_not_found_for_unknown_patient(self, service, repos) -> None:
        doctor_user = _user(id=1, role=UserRole.doctor)
        repos["doctors"].get_by_user_id.return_value = _doctor_profile(id=1, user=doctor_user)
        repos["patients"].get_by_uuid.return_value = None

        payload = MedicalRecordCreateRequest(patient_id=uuid_pkg.uuid4(), visit_date=datetime.now(timezone.utc))
        with pytest.raises(NotFoundError):
            service.create_record(payload, current_user=doctor_user)


class TestGetRecord:
    def test_patient_can_read_own_record(self, service, repos) -> None:
        patient_user = _user(id=2, role=UserRole.patient)
        patient = _patient_profile(id=1, user=patient_user)
        doctor = _doctor_profile(id=1, user=_user(id=1, role=UserRole.doctor))
        record = _record(id=1, patient=patient, doctor=doctor)
        repos["records"].get_by_uuid.return_value = record

        assert service.get_record(record.uuid, current_user=patient_user) is record

    def test_patient_cannot_read_someone_elses_record(self, service, repos) -> None:
        other_patient_user = _user(id=3, role=UserRole.patient)
        patient = _patient_profile(id=1, user=_user(id=2, role=UserRole.patient))
        doctor = _doctor_profile(id=1, user=_user(id=1, role=UserRole.doctor))
        record = _record(id=1, patient=patient, doctor=doctor)
        repos["records"].get_by_uuid.return_value = record

        with pytest.raises(PermissionDeniedError):
            service.get_record(record.uuid, current_user=other_patient_user)

    def test_treating_doctor_can_read(self, service, repos) -> None:
        doctor_user = _user(id=1, role=UserRole.doctor)
        doctor = _doctor_profile(id=1, user=doctor_user)
        patient = _patient_profile(id=1, user=_user(id=2, role=UserRole.patient))
        record = _record(id=1, patient=patient, doctor=doctor)
        repos["records"].get_by_uuid.return_value = record
        repos["doctors"].get_by_user_id.return_value = doctor
        repos["appointments"].doctor_has_treated_patient.return_value = True

        assert service.get_record(record.uuid, current_user=doctor_user) is record

    def test_non_treating_doctor_cannot_read(self, service, repos) -> None:
        other_doctor_user = _user(id=5, role=UserRole.doctor)
        doctor = _doctor_profile(id=1, user=_user(id=1, role=UserRole.doctor))
        patient = _patient_profile(id=1, user=_user(id=2, role=UserRole.patient))
        record = _record(id=1, patient=patient, doctor=doctor)
        repos["records"].get_by_uuid.return_value = record
        repos["doctors"].get_by_user_id.return_value = _doctor_profile(id=5, user=other_doctor_user)
        repos["appointments"].doctor_has_treated_patient.return_value = False

        with pytest.raises(PermissionDeniedError):
            service.get_record(record.uuid, current_user=other_doctor_user)

    def test_raises_not_found_for_unknown_uuid(self, service, repos) -> None:
        repos["records"].get_by_uuid.return_value = None
        with pytest.raises(NotFoundError):
            service.get_record(uuid_pkg.uuid4(), current_user=_user(id=1, role=UserRole.admin))


class TestUpdateRecordAndDiagnoses:
    def test_authoring_doctor_can_update(self, service, repos) -> None:
        doctor_user = _user(id=1, role=UserRole.doctor)
        doctor = _doctor_profile(id=1, user=doctor_user)
        patient = _patient_profile(id=1, user=_user(id=2, role=UserRole.patient))
        record = _record(id=1, patient=patient, doctor=doctor)
        repos["records"].get_by_uuid.return_value = record
        repos["doctors"].get_by_user_id.return_value = doctor

        updated = service.update_record(record.uuid, MedicalRecordUpdateRequest(chief_complaint="Fever"), current_user=doctor_user)
        assert updated.chief_complaint == "Fever"

    def test_other_doctor_cannot_update(self, service, repos) -> None:
        other_doctor_user = _user(id=5, role=UserRole.doctor)
        doctor = _doctor_profile(id=1, user=_user(id=1, role=UserRole.doctor))
        patient = _patient_profile(id=1, user=_user(id=2, role=UserRole.patient))
        record = _record(id=1, patient=patient, doctor=doctor)
        repos["records"].get_by_uuid.return_value = record
        repos["doctors"].get_by_user_id.return_value = _doctor_profile(id=5, user=other_doctor_user)

        with pytest.raises(PermissionDeniedError):
            service.update_record(record.uuid, MedicalRecordUpdateRequest(chief_complaint="Fever"), current_user=other_doctor_user)

    def test_authoring_doctor_can_add_diagnosis(self, service, repos) -> None:
        doctor_user = _user(id=1, role=UserRole.doctor)
        doctor = _doctor_profile(id=1, user=doctor_user)
        patient = _patient_profile(id=1, user=_user(id=2, role=UserRole.patient))
        record = _record(id=1, patient=patient, doctor=doctor)
        repos["records"].get_by_uuid.return_value = record
        repos["doctors"].get_by_user_id.return_value = doctor

        payload = DiagnosisCreateRequest(diagnosis_name="Flu", status=DiagnosisStatus.active, diagnosed_date=date.today())
        diagnosis = service.add_diagnosis(record.uuid, payload, current_user=doctor_user)
        assert diagnosis.diagnosis_name == "Flu"
