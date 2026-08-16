"""Unit tests for DashboardService — repositories mocked, no database required."""

from __future__ import annotations

import uuid as uuid_pkg
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock

import pytest

from app.core.exceptions import NotFoundError
from app.models.enums import AppointmentStatus, AppointmentType, UserRole
from app.models.user import User
from app.schemas.analytics import AnalyticsSummary
from app.services.dashboard_service import DashboardService


def _user(*, id: int, role: UserRole) -> User:
    u = User(full_name="Test", username=f"u{id}", email=f"u{id}@x.com", hashed_password="x", role=role, is_active=True)
    u.id = id
    u.uuid = uuid_pkg.uuid4()
    return u


def _appointment(*, status: AppointmentStatus, scheduled_at: datetime) -> MagicMock:
    appt = MagicMock()
    appt.uuid = uuid_pkg.uuid4()
    appt.status = status
    appt.scheduled_at = scheduled_at
    appt.appointment_type = AppointmentType.regular
    appt.duration_minutes = 30
    appt.reason = None
    appt.cancellation_reason = None
    appt.consultation_notes = None
    appt.created_at = scheduled_at
    appt.patient.uuid = uuid_pkg.uuid4()
    appt.patient.user.full_name = "Pat Patient"
    appt.doctor.uuid = uuid_pkg.uuid4()
    appt.doctor.user.full_name = "Dr. Doc"
    appt.doctor.specialization = "Cardiology"
    return appt


@pytest.fixture
def repos() -> dict[str, MagicMock]:
    return {
        "users": MagicMock(),
        "doctors": MagicMock(),
        "patients": MagicMock(),
        "appointments": MagicMock(),
        "notifications": MagicMock(),
        "prescriptions": MagicMock(),
        "health_metrics": MagicMock(),
        "analytics": MagicMock(),
    }


@pytest.fixture
def service(repos: dict[str, MagicMock]) -> DashboardService:
    return DashboardService(
        user_repository=repos["users"],
        doctor_repository=repos["doctors"],
        patient_repository=repos["patients"],
        appointment_repository=repos["appointments"],
        notification_repository=repos["notifications"],
        prescription_repository=repos["prescriptions"],
        health_metric_repository=repos["health_metrics"],
        analytics_service=repos["analytics"],
    )


class TestAdminSummary:
    def test_bundles_counts_and_analytics(self, service, repos) -> None:
        repos["users"].list_filtered.return_value = ([], 42)
        repos["doctors"].list_filtered.return_value = ([], 5)
        repos["patients"].list_filtered.return_value = ([], 30)
        repos["notifications"].unread_count.return_value = 3
        repos["analytics"].get_summary.return_value = AnalyticsSummary(
            appointments_by_status=[],
            appointments_by_day=[],
            patients_by_gender=[],
            patients_by_blood_group=[],
            doctors_by_specialization=[],
        )

        summary = service.get_admin_summary(current_user=_user(id=1, role=UserRole.admin))

        assert summary.total_users == 42
        assert summary.total_doctors == 5
        assert summary.total_patients == 30
        assert summary.unread_notifications == 3
        repos["analytics"].get_summary.assert_called_once_with(days=7)


class TestDoctorSummary:
    def test_raises_not_found_without_a_doctor_profile(self, service, repos) -> None:
        repos["doctors"].get_by_user_id.return_value = None
        with pytest.raises(NotFoundError):
            service.get_doctor_summary(current_user=_user(id=1, role=UserRole.doctor))

    def test_counts_today_and_upcoming(self, service, repos) -> None:
        doctor_profile = MagicMock(id=1, consultation_fee=100)
        doctor_profile.user.is_active = True
        repos["doctors"].get_by_user_id.return_value = doctor_profile
        now = datetime.now(timezone.utc)

        def _list_by_doctor(*, doctor_id, status, limit, offset):
            if status == AppointmentStatus.scheduled:
                return [_appointment(status=status, scheduled_at=now + timedelta(seconds=10))], 1
            if status == AppointmentStatus.confirmed:
                return [_appointment(status=status, scheduled_at=now + timedelta(days=1))], 1
            return [], 0

        repos["appointments"].list_by_doctor.side_effect = _list_by_doctor
        repos["notifications"].unread_count.return_value = 0

        summary = service.get_doctor_summary(current_user=_user(id=1, role=UserRole.doctor))

        assert summary.today_appointment_count == 1
        assert summary.pending_confirmation_count == 1
        assert len(summary.upcoming_appointments) == 2
        assert summary.upcoming_appointments[0].scheduled_at < summary.upcoming_appointments[1].scheduled_at
        assert summary.is_active is True

    def test_handles_unset_consultation_fee(self, service, repos) -> None:
        doctor_profile = MagicMock(id=1, consultation_fee=None)
        doctor_profile.user.is_active = True
        repos["doctors"].get_by_user_id.return_value = doctor_profile
        repos["appointments"].list_by_doctor.return_value = ([], 0)
        repos["notifications"].unread_count.return_value = 0

        summary = service.get_doctor_summary(current_user=_user(id=1, role=UserRole.doctor))

        assert summary.consultation_fee is None


class TestPatientSummary:
    def test_raises_not_found_without_a_patient_profile(self, service, repos) -> None:
        repos["patients"].get_by_user_id.return_value = None
        with pytest.raises(NotFoundError):
            service.get_patient_summary(current_user=_user(id=1, role=UserRole.patient))

    def test_picks_soonest_upcoming_appointment(self, service, repos) -> None:
        patient_profile = MagicMock(
            id=1, blood_group=MagicMock(value="O+"), emergency_contact_name="Jane", emergency_contact_phone="123"
        )
        repos["patients"].get_by_user_id.return_value = patient_profile
        now = datetime.now(timezone.utc)
        soon = _appointment(status=AppointmentStatus.scheduled, scheduled_at=now + timedelta(hours=2))
        later = _appointment(status=AppointmentStatus.confirmed, scheduled_at=now + timedelta(days=3))

        def _list_by_patient(*, patient_id, status, limit, offset):
            if status == AppointmentStatus.scheduled:
                return [soon], 1
            if status == AppointmentStatus.confirmed:
                return [later], 1
            return [], 0

        repos["appointments"].list_by_patient.side_effect = _list_by_patient
        repos["notifications"].unread_count.return_value = 2
        repos["prescriptions"].list_by_patient.return_value = ([], 0)
        repos["health_metrics"].list_by_patient.return_value = ([], 0)

        summary = service.get_patient_summary(current_user=_user(id=1, role=UserRole.patient))

        assert summary.blood_group == "O+"
        assert summary.has_emergency_contact is True
        assert summary.next_appointment is not None
        assert summary.next_appointment.scheduled_at == soon.scheduled_at

    def test_no_upcoming_appointment_is_none(self, service, repos) -> None:
        patient_profile = MagicMock(
            id=1, blood_group=MagicMock(value="A-"), emergency_contact_name=None, emergency_contact_phone=None
        )
        repos["patients"].get_by_user_id.return_value = patient_profile
        repos["appointments"].list_by_patient.return_value = ([], 0)
        repos["notifications"].unread_count.return_value = 0
        repos["prescriptions"].list_by_patient.return_value = ([], 0)
        repos["health_metrics"].list_by_patient.return_value = ([], 0)

        summary = service.get_patient_summary(current_user=_user(id=1, role=UserRole.patient))

        assert summary.next_appointment is None
        assert summary.has_emergency_contact is False
