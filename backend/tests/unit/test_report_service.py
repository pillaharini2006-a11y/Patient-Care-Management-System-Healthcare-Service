"""Unit tests for ReportService — repositories mocked, no database required."""

from __future__ import annotations

import uuid as uuid_pkg
from datetime import date
from unittest.mock import MagicMock

import pytest

from app.core.exceptions import NotFoundError, PermissionDeniedError
from app.models.enums import ReportType, UserRole
from app.models.profile import DoctorProfile, PatientProfile
from app.models.user import User
from app.schemas.report import MedicalReportCreateRequest, SurgeryHistoryCreateRequest
from app.services.report_service import ReportService


def _user(*, id: int, role: UserRole) -> User:
    u = User(full_name="Test", username=f"u{id}", email=f"u{id}@x.com", hashed_password="x", role=role, is_active=True)
    u.id = id
    u.uuid = uuid_pkg.uuid4()
    return u


def _doctor(*, id: int, user: User) -> DoctorProfile:
    p = DoctorProfile(user_id=user.id, specialization="Cardiology", license_number=f"LIC-{id}")
    p.id = id
    return p


def _patient(*, id: int, user: User) -> PatientProfile:
    p = PatientProfile(user_id=user.id, date_of_birth=date(1990, 1, 1), gender="male")
    p.id = id
    p.uuid = uuid_pkg.uuid4()
    return p


@pytest.fixture
def repos() -> dict[str, MagicMock]:
    mocks = {"reports": MagicMock(), "surgeries": MagicMock(), "patients": MagicMock(), "doctors": MagicMock(), "appointments": MagicMock()}

    def _fake_create(instance):
        instance.id = 999
        return instance

    mocks["reports"].create.side_effect = _fake_create
    mocks["surgeries"].create.side_effect = _fake_create
    return mocks


@pytest.fixture
def service(repos: dict[str, MagicMock]) -> ReportService:
    return ReportService(
        report_repository=repos["reports"],
        surgery_repository=repos["surgeries"],
        patient_repository=repos["patients"],
        doctor_repository=repos["doctors"],
        appointment_repository=repos["appointments"],
    )


class TestCreateReport:
    def test_treating_doctor_can_create(self, service, repos) -> None:
        doctor_user = _user(id=1, role=UserRole.doctor)
        doctor = _doctor(id=1, user=doctor_user)
        patient = _patient(id=1, user=_user(id=2, role=UserRole.patient))
        repos["doctors"].get_by_user_id.return_value = doctor
        repos["patients"].get_by_uuid.return_value = patient
        repos["appointments"].doctor_has_treated_patient.return_value = True

        payload = MedicalReportCreateRequest(
            patient_id=patient.uuid, report_type=ReportType.lab, report_name="CBC", report_date=date.today()
        )
        report = service.create_report(payload, current_user=doctor_user)
        assert report.patient_id == patient.id
        assert report.doctor_id == doctor.id

    def test_non_treating_doctor_denied(self, service, repos) -> None:
        doctor_user = _user(id=1, role=UserRole.doctor)
        repos["doctors"].get_by_user_id.return_value = _doctor(id=1, user=doctor_user)
        patient = _patient(id=1, user=_user(id=2, role=UserRole.patient))
        repos["patients"].get_by_uuid.return_value = patient
        repos["appointments"].doctor_has_treated_patient.return_value = False

        payload = MedicalReportCreateRequest(
            patient_id=patient.uuid, report_type=ReportType.lab, report_name="CBC", report_date=date.today()
        )
        with pytest.raises(PermissionDeniedError):
            service.create_report(payload, current_user=doctor_user)

    def test_unknown_patient_raises_not_found(self, service, repos) -> None:
        doctor_user = _user(id=1, role=UserRole.doctor)
        repos["doctors"].get_by_user_id.return_value = _doctor(id=1, user=doctor_user)
        repos["patients"].get_by_uuid.return_value = None

        payload = MedicalReportCreateRequest(
            patient_id=uuid_pkg.uuid4(), report_type=ReportType.lab, report_name="CBC", report_date=date.today()
        )
        with pytest.raises(NotFoundError):
            service.create_report(payload, current_user=doctor_user)


class TestCreateSurgeryRecord:
    def test_treating_doctor_can_create(self, service, repos) -> None:
        doctor_user = _user(id=1, role=UserRole.doctor)
        doctor = _doctor(id=1, user=doctor_user)
        patient = _patient(id=1, user=_user(id=2, role=UserRole.patient))
        repos["doctors"].get_by_user_id.return_value = doctor
        repos["patients"].get_by_uuid.return_value = patient
        repos["appointments"].doctor_has_treated_patient.return_value = True

        payload = SurgeryHistoryCreateRequest(patient_id=patient.uuid, surgery_name="Appendectomy", surgery_date=date.today())
        surgery = service.create_surgery_record(payload, current_user=doctor_user)
        assert surgery.patient_id == patient.id

    def test_admin_is_denied_reports_access(self, service, repos) -> None:
        admin_user = _user(id=1, role=UserRole.admin)
        patient = _patient(id=1, user=_user(id=2, role=UserRole.patient))
        repos["patients"].get_by_uuid.return_value = patient

        payload = SurgeryHistoryCreateRequest(patient_id=patient.uuid, surgery_name="Appendectomy", surgery_date=date.today())
        with pytest.raises(PermissionDeniedError):
            service.create_surgery_record(payload, current_user=admin_user)


class TestDeleteReport:
    def test_treating_doctor_can_delete(self, service, repos) -> None:
        doctor_user = _user(id=1, role=UserRole.doctor)
        doctor = _doctor(id=1, user=doctor_user)
        report_mock = MagicMock(patient_id=1)
        repos["reports"].get_by_uuid.return_value = report_mock
        repos["doctors"].get_by_user_id.return_value = doctor
        repos["appointments"].doctor_has_treated_patient.return_value = True

        service.delete_report(uuid_pkg.uuid4(), current_user=doctor_user)
        repos["reports"].delete.assert_called_once_with(report_mock)

    def test_non_doctor_cannot_delete(self, service, repos) -> None:
        patient_user = _user(id=2, role=UserRole.patient)
        with pytest.raises(PermissionDeniedError):
            service.delete_report(uuid_pkg.uuid4(), current_user=patient_user)

