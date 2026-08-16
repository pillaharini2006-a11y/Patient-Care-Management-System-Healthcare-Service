"""Unit tests for HealthMetricService — repositories mocked, no database required."""

from __future__ import annotations

import uuid as uuid_pkg
from datetime import date
from unittest.mock import MagicMock

import pytest

from app.core.exceptions import NotFoundError, PermissionDeniedError
from app.models.enums import MetricType, UserRole
from app.models.profile import DoctorProfile, PatientProfile
from app.models.user import User
from app.schemas.health_metric import HealthMetricCreateRequest
from app.services.health_metric_service import HealthMetricService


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
    mocks = {"metrics": MagicMock(), "patients": MagicMock(), "doctors": MagicMock(), "appointments": MagicMock()}

    def _fake_create(instance):
        instance.id = 999
        return instance

    mocks["metrics"].create.side_effect = _fake_create
    return mocks


@pytest.fixture
def service(repos: dict[str, MagicMock]) -> HealthMetricService:
    return HealthMetricService(
        metric_repository=repos["metrics"],
        patient_repository=repos["patients"],
        doctor_repository=repos["doctors"],
        appointment_repository=repos["appointments"],
    )


def _payload() -> HealthMetricCreateRequest:
    return HealthMetricCreateRequest(metric_type=MetricType.heart_rate, value=72, unit="bpm")


class TestRecordOwn:
    def test_patient_can_record_own_metric(self, service, repos) -> None:
        patient_user = _user(id=1, role=UserRole.patient)
        repos["patients"].get_by_user_id.return_value = _patient(id=1, user=patient_user)

        metric = service.record_own(_payload(), current_user=patient_user)
        assert metric.metric_type == MetricType.heart_rate
        repos["metrics"].db.commit.assert_called_once()

    def test_raises_not_found_without_a_patient_profile(self, service, repos) -> None:
        repos["patients"].get_by_user_id.return_value = None
        with pytest.raises(NotFoundError):
            service.record_own(_payload(), current_user=_user(id=1, role=UserRole.patient))


class TestRecordForPatient:
    def test_treating_doctor_can_record(self, service, repos) -> None:
        doctor_user = _user(id=1, role=UserRole.doctor)
        doctor = _doctor(id=1, user=doctor_user)
        patient = _patient(id=1, user=_user(id=2, role=UserRole.patient))
        repos["doctors"].get_by_user_id.return_value = doctor
        repos["patients"].get_by_uuid.return_value = patient
        repos["appointments"].doctor_has_treated_patient.return_value = True

        metric = service.record_for_patient(patient.uuid, _payload(), current_user=doctor_user)
        assert metric.patient_id == patient.id

    def test_non_treating_doctor_is_denied(self, service, repos) -> None:
        doctor_user = _user(id=1, role=UserRole.doctor)
        doctor = _doctor(id=1, user=doctor_user)
        patient = _patient(id=1, user=_user(id=2, role=UserRole.patient))
        repos["doctors"].get_by_user_id.return_value = doctor
        repos["patients"].get_by_uuid.return_value = patient
        repos["appointments"].doctor_has_treated_patient.return_value = False

        with pytest.raises(PermissionDeniedError):
            service.record_for_patient(patient.uuid, _payload(), current_user=doctor_user)
