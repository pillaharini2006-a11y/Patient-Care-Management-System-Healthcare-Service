"""Unit tests for PrescriptionService — repositories mocked, no database required."""

from __future__ import annotations

import uuid as uuid_pkg
from datetime import date, datetime, timezone
from unittest.mock import MagicMock

import pytest

from app.core.exceptions import NotFoundError, PermissionDeniedError
from app.models.enums import UserRole
from app.models.medical_record import MedicalRecord, Prescription
from app.models.profile import DoctorProfile, PatientProfile
from app.models.user import User
from app.schemas.prescription import PrescriptionCreateRequest, PrescriptionItemCreateRequest
from app.services.prescription_service import PrescriptionService


def _user(*, id: int, role: UserRole) -> User:
    u = User(full_name="Test", username=f"u{id}", email=f"u{id}@x.com", hashed_password="x", role=role, is_active=True)
    u.id = id
    u.uuid = uuid_pkg.uuid4()
    return u


def _doctor(*, id: int, user: User) -> DoctorProfile:
    p = DoctorProfile(user_id=user.id, specialization="Cardiology", license_number=f"LIC-{id}")
    p.id = id
    p.uuid = uuid_pkg.uuid4()
    p.user = user
    return p


def _patient(*, id: int, user: User) -> PatientProfile:
    p = PatientProfile(user_id=user.id, date_of_birth=date(1990, 1, 1), gender="male")
    p.id = id
    p.uuid = uuid_pkg.uuid4()
    p.user = user
    return p


def _record(*, id: int, patient: PatientProfile, doctor: DoctorProfile) -> MedicalRecord:
    r = MedicalRecord(patient_id=patient.id, doctor_id=doctor.id, visit_date=datetime.now(timezone.utc))
    r.id = id
    r.uuid = uuid_pkg.uuid4()
    return r


def _prescription(*, id: int, patient: PatientProfile, doctor: DoctorProfile, record: MedicalRecord) -> Prescription:
    p = Prescription(
        medical_record_id=record.id, doctor_id=doctor.id, patient_id=patient.id, prescribed_date=date.today()
    )
    p.id = id
    p.uuid = uuid_pkg.uuid4()
    p.patient = patient
    p.doctor = doctor
    p.medical_record = record
    p.items = []
    p.created_at = datetime.now(timezone.utc)
    return p


@pytest.fixture
def repos() -> dict[str, MagicMock]:
    mocks = {"prescriptions": MagicMock(), "patients": MagicMock(), "doctors": MagicMock(), "appointments": MagicMock()}

    def _fake_create(instance):
        instance.id = 999
        return instance

    mocks["prescriptions"].create.side_effect = _fake_create
    mocks["prescriptions"].add_item.side_effect = _fake_create
    return mocks


@pytest.fixture
def service(repos: dict[str, MagicMock]) -> PrescriptionService:
    return PrescriptionService(
        prescription_repository=repos["prescriptions"],
        patient_repository=repos["patients"],
        doctor_repository=repos["doctors"],
        appointment_repository=repos["appointments"],
    )


def _payload(record_uuid) -> PrescriptionCreateRequest:
    return PrescriptionCreateRequest(
        medical_record_id=record_uuid,
        prescribed_date=date.today(),
        items=[PrescriptionItemCreateRequest(medicine_name="Amoxicillin", dosage="500mg", frequency="3x/day")],
    )


class TestCreatePrescription:
    def test_creates_when_caller_authored_the_record(self, service, repos) -> None:
        doctor_user = _user(id=1, role=UserRole.doctor)
        doctor = _doctor(id=1, user=doctor_user)
        patient = _patient(id=1, user=_user(id=2, role=UserRole.patient))
        record = _record(id=1, patient=patient, doctor=doctor)

        repos["doctors"].get_by_user_id.return_value = doctor
        repos["prescriptions"].get_medical_record_by_uuid.return_value = record
        final_prescription = _prescription(id=1, patient=patient, doctor=doctor, record=record)
        repos["prescriptions"].get_by_uuid.return_value = final_prescription

        result = service.create_prescription(_payload(record.uuid), current_user=doctor_user)
        assert result is final_prescription
        repos["prescriptions"].db.commit.assert_called_once()

    def test_rejects_when_caller_did_not_author_the_record(self, service, repos) -> None:
        doctor_user = _user(id=5, role=UserRole.doctor)
        other_doctor = _doctor(id=1, user=_user(id=1, role=UserRole.doctor))
        patient = _patient(id=1, user=_user(id=2, role=UserRole.patient))
        record = _record(id=1, patient=patient, doctor=other_doctor)

        repos["doctors"].get_by_user_id.return_value = _doctor(id=5, user=doctor_user)
        repos["prescriptions"].get_medical_record_by_uuid.return_value = record

        with pytest.raises(PermissionDeniedError):
            service.create_prescription(_payload(record.uuid), current_user=doctor_user)

    def test_raises_not_found_for_unknown_record(self, service, repos) -> None:
        doctor_user = _user(id=1, role=UserRole.doctor)
        repos["doctors"].get_by_user_id.return_value = _doctor(id=1, user=doctor_user)
        repos["prescriptions"].get_medical_record_by_uuid.return_value = None

        with pytest.raises(NotFoundError):
            service.create_prescription(_payload(uuid_pkg.uuid4()), current_user=doctor_user)


class TestGetPrescription:
    def test_patient_can_read_own(self, service, repos) -> None:
        patient_user = _user(id=2, role=UserRole.patient)
        patient = _patient(id=1, user=patient_user)
        doctor = _doctor(id=1, user=_user(id=1, role=UserRole.doctor))
        record = _record(id=1, patient=patient, doctor=doctor)
        prescription = _prescription(id=1, patient=patient, doctor=doctor, record=record)
        repos["prescriptions"].get_by_uuid.return_value = prescription

        assert service.get_prescription(prescription.uuid, current_user=patient_user) is prescription

    def test_other_patient_cannot_read(self, service, repos) -> None:
        other_patient_user = _user(id=9, role=UserRole.patient)
        patient = _patient(id=1, user=_user(id=2, role=UserRole.patient))
        doctor = _doctor(id=1, user=_user(id=1, role=UserRole.doctor))
        record = _record(id=1, patient=patient, doctor=doctor)
        prescription = _prescription(id=1, patient=patient, doctor=doctor, record=record)
        repos["prescriptions"].get_by_uuid.return_value = prescription

        with pytest.raises(PermissionDeniedError):
            service.get_prescription(prescription.uuid, current_user=other_patient_user)


class TestUpdateAndDeletePrescription:
    def test_doctor_can_update_own_prescription(self, service, repos) -> None:
        doctor_user = _user(id=1, role=UserRole.doctor)
        doctor = _doctor(id=1, user=doctor_user)
        patient = _patient(id=1, user=_user(id=2, role=UserRole.patient))
        record = _record(id=1, patient=patient, doctor=doctor)
        prescription = _prescription(id=1, patient=patient, doctor=doctor, record=record)

        repos["doctors"].get_by_user_id.return_value = doctor
        repos["prescriptions"].get_by_uuid.return_value = prescription

        from app.schemas.prescription import PrescriptionUpdateRequest, PrescriptionItemCreateRequest
        update_payload = PrescriptionUpdateRequest(
            notes="Updated notes",
            items=[PrescriptionItemCreateRequest(medicine_name="Paracetamol", dosage="650mg", frequency="2x/day", timing="Morning, Evening, After food")]
        )

        result = service.update_prescription(prescription.uuid, update_payload, current_user=doctor_user)
        assert result is prescription
        assert prescription.notes == "Updated notes"
        repos["prescriptions"].clear_items.assert_called_once_with(prescription.id)

    def test_doctor_can_delete_own_prescription(self, service, repos) -> None:
        doctor_user = _user(id=1, role=UserRole.doctor)
        doctor = _doctor(id=1, user=doctor_user)
        patient = _patient(id=1, user=_user(id=2, role=UserRole.patient))
        record = _record(id=1, patient=patient, doctor=doctor)
        prescription = _prescription(id=1, patient=patient, doctor=doctor, record=record)

        repos["doctors"].get_by_user_id.return_value = doctor
        repos["prescriptions"].get_by_uuid.return_value = prescription

        service.delete_prescription(prescription.uuid, current_user=doctor_user)
        repos["prescriptions"].delete_prescription.assert_called_once_with(prescription)

    def test_generate_prescription_html(self, service, repos) -> None:
        patient_user = _user(id=2, role=UserRole.patient)
        patient = _patient(id=1, user=patient_user)
        doctor = _doctor(id=1, user=_user(id=1, role=UserRole.doctor))
        record = _record(id=1, patient=patient, doctor=doctor)
        prescription = _prescription(id=1, patient=patient, doctor=doctor, record=record)
        repos["prescriptions"].get_by_uuid.return_value = prescription

        html = service.generate_prescription_html(prescription.uuid, current_user=patient_user)
        assert "SmartCare Medical Center" in html
        assert "Rx" in html
