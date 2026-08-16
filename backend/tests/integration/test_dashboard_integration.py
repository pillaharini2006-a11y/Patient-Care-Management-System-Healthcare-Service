"""Integration tests for `/dashboard/summary` over the real HTTP stack
(Module 20) — same `TestClient` + dependency-override pattern as
`test_authorization_integration.py`. `DashboardService` itself is
unit-tested against mocked repositories in `test_dashboard_service.py`;
this file only exercises the endpoint's role-dispatch and auth boundary.
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from app.api.v1.deps import get_current_user, get_dashboard_service, get_user_repository
from app.core.security import create_access_token
from app.main import app
from app.models.enums import UserRole
from app.models.user import User
from app.schemas.dashboard import AdminDashboardSummary, DoctorDashboardSummary, PatientDashboardSummary


def _make_user(*, id: int, role: UserRole) -> User:
    user = User(
        full_name="Test User",
        username=f"user{id}",
        email=f"user{id}@example.com",
        hashed_password="irrelevant-for-this-test",
        role=role,
        is_active=True,
    )
    user.id = id
    return user


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


def _authorize_as(role: UserRole) -> dict[str, str]:
    user = _make_user(id=1, role=role)
    repo = MagicMock()
    repo.get_by_id.return_value = user
    app.dependency_overrides[get_user_repository] = lambda: repo
    token = create_access_token(user_id=1, role=role.value)
    return {"Authorization": f"Bearer {token}"}


class TestDashboardRoleDispatch:
    def test_admin_gets_admin_summary(self, client: TestClient) -> None:
        headers = _authorize_as(UserRole.admin)
        service = MagicMock()
        service.get_admin_summary.return_value = AdminDashboardSummary(
            total_users=1,
            total_doctors=0,
            total_patients=0,
            unread_notifications=0,
            appointments_by_status=[],
            appointments_last_7_days=[],
        )
        app.dependency_overrides[get_dashboard_service] = lambda: service
        try:
            response = client.get("/api/v1/dashboard/summary", headers=headers)
            assert response.status_code == 200
            assert response.json()["total_users"] == 1
            service.get_admin_summary.assert_called_once()
            service.get_doctor_summary.assert_not_called()
            service.get_patient_summary.assert_not_called()
        finally:
            app.dependency_overrides.clear()

    def test_doctor_gets_doctor_summary(self, client: TestClient) -> None:
        headers = _authorize_as(UserRole.doctor)
        service = MagicMock()
        service.get_doctor_summary.return_value = DoctorDashboardSummary(
            is_active=True,
            consultation_fee=None,
            today_appointment_count=0,
            pending_confirmation_count=0,
            unread_notifications=0,
            upcoming_appointments=[],
        )
        app.dependency_overrides[get_dashboard_service] = lambda: service
        try:
            response = client.get("/api/v1/dashboard/summary", headers=headers)
            assert response.status_code == 200
            assert response.json()["is_active"] is True
            service.get_doctor_summary.assert_called_once()
            service.get_admin_summary.assert_not_called()
        finally:
            app.dependency_overrides.clear()

    def test_patient_gets_patient_summary(self, client: TestClient) -> None:
        headers = _authorize_as(UserRole.patient)
        service = MagicMock()
        service.get_patient_summary.return_value = PatientDashboardSummary(
            blood_group="O+",
            has_emergency_contact=False,
            unread_notifications=0,
            next_appointment=None,
            recent_prescriptions=[],
            recent_health_metrics=[],
        )
        app.dependency_overrides[get_dashboard_service] = lambda: service
        try:
            response = client.get("/api/v1/dashboard/summary", headers=headers)
            assert response.status_code == 200
            assert response.json()["blood_group"] == "O+"
            service.get_patient_summary.assert_called_once()
        finally:
            app.dependency_overrides.clear()

    def test_requires_authentication(self, client: TestClient) -> None:
        response = client.get("/api/v1/dashboard/summary")
        assert response.status_code == 401
