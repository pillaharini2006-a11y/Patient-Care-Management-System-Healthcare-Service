"""Integration tests for the /patients endpoints (Module 10) over the real
HTTP stack — real middleware, routing, dependency resolution, and exception
handlers, with only the DB-touching repositories overridden (no reachable
PostgreSQL instance in this environment; see tests/conftest.py).

Covers the permission-matrix distinction that makes this router different
from Module 9's `/doctors`: there is no public/cross-role directory here —
`GET /patients` and `GET /patients/{id}` are admin-only, `/patients/me` is
patient-only, and a doctor gets 403 from *every* route on this router
(no relationship-based access yet — see `PatientService`'s module docstring).
"""

from __future__ import annotations

import uuid as uuid_pkg
from datetime import date, datetime, timezone
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from app.api.v1.deps import get_patient_repository, get_user_repository
from app.core.security import create_access_token
from app.main import app
from app.models.enums import BloodGroupType, GenderType, UserRole
from app.models.profile import PatientProfile
from app.models.user import User


def _make_user(*, id: int, role: UserRole, is_active: bool = True) -> User:
    user = User(
        full_name="Test User",
        username=f"user{id}",
        email=f"user{id}@example.com",
        hashed_password="irrelevant-for-this-test",
        role=role,
        is_active=is_active,
    )
    user.id = id
    user.uuid = uuid_pkg.uuid4()
    user.created_at = datetime.now(timezone.utc)
    return user


def _make_profile(*, user: User, **overrides: object) -> PatientProfile:
    defaults: dict[str, object] = {
        "user_id": user.id,
        "date_of_birth": date(1990, 1, 1),
        "gender": GenderType.female,
        "phone": None,
        "address": None,
        "blood_group": BloodGroupType.unknown,
        "emergency_contact_name": None,
        "emergency_contact_phone": None,
    }
    defaults.update(overrides)
    profile = PatientProfile(**defaults)
    profile.id = 1
    profile.uuid = uuid_pkg.uuid4()
    profile.created_at = datetime.now(timezone.utc)
    profile.user = user
    return profile


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


@pytest.fixture(autouse=True)
def _clear_overrides():
    yield
    app.dependency_overrides.clear()


def _authorize_as(
    role: UserRole, *, user_repo: MagicMock | None = None, patient_repo: MagicMock | None = None
) -> tuple[dict[str, str], User]:
    caller = _make_user(id=1, role=role)
    u_repo = user_repo or MagicMock()
    u_repo.get_by_id.return_value = caller
    app.dependency_overrides[get_user_repository] = lambda: u_repo
    app.dependency_overrides[get_patient_repository] = lambda: (patient_repo or MagicMock())
    token = create_access_token(user_id=1, role=role.value)
    return {"Authorization": f"Bearer {token}"}, caller


class TestPatientListAndDetailAreAdminOnly:
    """No public directory here — every non-self read is admin-gated."""

    def test_admin_may_list_patients(self, client: TestClient) -> None:
        patient_repo = MagicMock()
        patient_repo.list_filtered.return_value = ([], 0)
        headers, _ = _authorize_as(UserRole.admin, patient_repo=patient_repo)

        response = client.get("/api/v1/patients", headers=headers)
        assert response.status_code == 200

    def test_doctor_is_forbidden_from_listing_patients(self, client: TestClient) -> None:
        headers, _ = _authorize_as(UserRole.doctor)
        response = client.get("/api/v1/patients", headers=headers)
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "PERMISSION_DENIED"

    def test_patient_is_forbidden_from_listing_patients(self, client: TestClient) -> None:
        headers, _ = _authorize_as(UserRole.patient)
        response = client.get("/api/v1/patients", headers=headers)
        assert response.status_code == 403

    def test_unauthenticated_is_401(self, client: TestClient) -> None:
        response = client.get("/api/v1/patients")
        assert response.status_code == 401

    def test_admin_can_get_one_patient(self, client: TestClient) -> None:
        patient_repo = MagicMock()
        profile = _make_profile(user=_make_user(id=2, role=UserRole.patient))
        patient_repo.get_by_uuid.return_value = profile
        headers, _ = _authorize_as(UserRole.admin, patient_repo=patient_repo)

        response = client.get(f"/api/v1/patients/{profile.uuid}", headers=headers)

        assert response.status_code == 200
        assert response.json()["blood_group"] == "unknown"

    def test_doctor_cannot_get_one_patient(self, client: TestClient) -> None:
        headers, _ = _authorize_as(UserRole.doctor)
        response = client.get(f"/api/v1/patients/{uuid_pkg.uuid4()}", headers=headers)
        assert response.status_code == 403

    def test_get_one_patient_returns_404_for_unknown_uuid(self, client: TestClient) -> None:
        patient_repo = MagicMock()
        patient_repo.get_by_uuid.return_value = None
        headers, _ = _authorize_as(UserRole.admin, patient_repo=patient_repo)

        response = client.get(f"/api/v1/patients/{uuid_pkg.uuid4()}", headers=headers)
        assert response.status_code == 404


class TestMyProfileIsPatientOnly:
    def test_patient_can_read_their_own_profile(self, client: TestClient) -> None:
        user = _make_user(id=1, role=UserRole.patient)
        profile = _make_profile(user=user)
        patient_repo = MagicMock()
        patient_repo.get_by_user_id.return_value = profile
        headers, _ = _authorize_as(UserRole.patient, patient_repo=patient_repo)

        response = client.get("/api/v1/patients/me", headers=headers)

        assert response.status_code == 200
        assert response.json()["date_of_birth"] == "1990-01-01"

    def test_admin_cannot_read_patients_me(self, client: TestClient) -> None:
        headers, _ = _authorize_as(UserRole.admin)
        response = client.get("/api/v1/patients/me", headers=headers)
        assert response.status_code == 403

    def test_doctor_cannot_read_patients_me(self, client: TestClient) -> None:
        headers, _ = _authorize_as(UserRole.doctor)
        response = client.get("/api/v1/patients/me", headers=headers)
        assert response.status_code == 403

    def test_patient_can_update_their_own_profile(self, client: TestClient) -> None:
        user = _make_user(id=1, role=UserRole.patient)
        profile = _make_profile(user=user)
        patient_repo = MagicMock()
        patient_repo.get_by_user_id.return_value = profile
        headers, _ = _authorize_as(UserRole.patient, patient_repo=patient_repo)

        response = client.patch("/api/v1/patients/me", json={"phone": "555-1234"}, headers=headers)

        assert response.status_code == 200
        assert response.json()["phone"] == "555-1234"

    def test_self_update_cannot_change_date_of_birth(self, client: TestClient) -> None:
        """The self-update schema has no date_of_birth field — an extra key
        in the body is silently ignored (Pydantic's default), not applied."""
        user = _make_user(id=1, role=UserRole.patient)
        profile = _make_profile(user=user, date_of_birth=date(1990, 1, 1))
        patient_repo = MagicMock()
        patient_repo.get_by_user_id.return_value = profile
        headers, _ = _authorize_as(UserRole.patient, patient_repo=patient_repo)

        response = client.patch("/api/v1/patients/me", json={"date_of_birth": "2000-01-01"}, headers=headers)

        assert response.status_code == 200
        assert response.json()["date_of_birth"] == "1990-01-01"


class TestAdminUpdatePatientProfile:
    def test_admin_can_change_date_of_birth(self, client: TestClient) -> None:
        patient_repo = MagicMock()
        profile = _make_profile(user=_make_user(id=2, role=UserRole.patient))
        patient_repo.get_by_uuid.return_value = profile
        headers, _ = _authorize_as(UserRole.admin, patient_repo=patient_repo)

        response = client.patch(
            f"/api/v1/patients/{profile.uuid}", json={"date_of_birth": "1985-05-05"}, headers=headers
        )

        assert response.status_code == 200
        assert response.json()["date_of_birth"] == "1985-05-05"

    def test_doctor_cannot_admin_update_a_patient(self, client: TestClient) -> None:
        headers, _ = _authorize_as(UserRole.doctor)
        response = client.patch(f"/api/v1/patients/{uuid_pkg.uuid4()}", json={"phone": "555-0000"}, headers=headers)
        assert response.status_code == 403
