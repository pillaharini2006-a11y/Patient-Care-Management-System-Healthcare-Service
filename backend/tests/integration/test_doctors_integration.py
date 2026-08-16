"""Integration tests for the /doctors endpoints (Module 9) over the real
HTTP stack — real middleware, routing, dependency resolution, and exception
handlers, with only the DB-touching repositories overridden (no reachable
PostgreSQL instance in this environment; see tests/conftest.py).

Covers the permission-matrix distinction that makes this router different
from Module 8's admin-only `/admin/users`: the directory (`GET /doctors`,
`GET /doctors/{id}`) is open to *any* authenticated role, `/doctors/me` is
doctor-only, and creation/admin-edit are admin-only — all three guard
shapes exercised against the real routes.
"""

from __future__ import annotations

import uuid as uuid_pkg
from datetime import datetime, timezone
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from app.api.v1.deps import get_doctor_repository, get_user_repository
from app.core.security import create_access_token
from app.main import app
from app.models.enums import UserRole
from app.models.profile import DoctorProfile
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


def _make_profile(*, user: User, **overrides: object) -> DoctorProfile:
    defaults: dict[str, object] = {
        "user_id": user.id,
        "specialization": "Cardiology",
        "license_number": "LIC-1",
        "years_of_experience": 5,
        "consultation_fee": 100.0,
        "phone": None,
        "qualification": None,
        "bio": None,
    }
    defaults.update(overrides)
    profile = DoctorProfile(**defaults)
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
    role: UserRole, *, user_repo: MagicMock | None = None, doctor_repo: MagicMock | None = None
) -> tuple[dict[str, str], User]:
    caller = _make_user(id=1, role=role)
    u_repo = user_repo or MagicMock()
    u_repo.get_by_id.return_value = caller
    app.dependency_overrides[get_user_repository] = lambda: u_repo
    app.dependency_overrides[get_doctor_repository] = lambda: (doctor_repo or MagicMock())
    token = create_access_token(user_id=1, role=role.value)
    return {"Authorization": f"Bearer {token}"}, caller


class TestDirectoryIsOpenToEveryRole:
    """GET /doctors and GET /doctors/{id} — any authenticated role."""

    @pytest.mark.parametrize("role", [UserRole.admin, UserRole.doctor, UserRole.patient])
    def test_any_role_may_list_the_directory(self, client: TestClient, role: UserRole) -> None:
        doctor_repo = MagicMock()
        doctor_repo.list_filtered.return_value = ([], 0)
        headers, _ = _authorize_as(role, doctor_repo=doctor_repo)

        response = client.get("/api/v1/doctors", headers=headers)
        assert response.status_code == 200

    def test_unauthenticated_is_401(self, client: TestClient) -> None:
        response = client.get("/api/v1/doctors")
        assert response.status_code == 401

    def test_directory_entry_never_includes_license_number(self, client: TestClient) -> None:
        doctor_repo = MagicMock()
        profile = _make_profile(user=_make_user(id=2, role=UserRole.doctor))
        doctor_repo.list_filtered.return_value = ([profile], 1)
        headers, _ = _authorize_as(UserRole.patient, doctor_repo=doctor_repo)

        response = client.get("/api/v1/doctors", headers=headers)

        assert response.status_code == 200
        body = response.json()["items"][0]
        assert "license_number" not in body
        assert "email" not in body
        assert body["specialization"] == "Cardiology"

    def test_get_one_doctor_returns_404_for_unknown_uuid(self, client: TestClient) -> None:
        doctor_repo = MagicMock()
        doctor_repo.get_by_uuid.return_value = None
        headers, _ = _authorize_as(UserRole.patient, doctor_repo=doctor_repo)

        response = client.get(f"/api/v1/doctors/{uuid_pkg.uuid4()}", headers=headers)
        assert response.status_code == 404

    def test_patient_sees_directory_shape_without_license_number(self, client: TestClient) -> None:
        doctor_repo = MagicMock()
        profile = _make_profile(user=_make_user(id=2, role=UserRole.doctor))
        doctor_repo.get_by_uuid.return_value = profile
        headers, _ = _authorize_as(UserRole.patient, doctor_repo=doctor_repo)

        response = client.get(f"/api/v1/doctors/{profile.uuid}", headers=headers)

        assert response.status_code == 200
        assert "license_number" not in response.json()

    def test_admin_sees_full_detail_shape_with_license_number(self, client: TestClient) -> None:
        doctor_repo = MagicMock()
        profile = _make_profile(user=_make_user(id=2, role=UserRole.doctor))
        doctor_repo.get_by_uuid.return_value = profile
        headers, _ = _authorize_as(UserRole.admin, doctor_repo=doctor_repo)

        response = client.get(f"/api/v1/doctors/{profile.uuid}", headers=headers)

        assert response.status_code == 200
        assert response.json()["license_number"] == "LIC-1"


class TestMyProfileIsDoctorOnly:
    def test_doctor_can_read_their_own_profile(self, client: TestClient) -> None:
        user = _make_user(id=1, role=UserRole.doctor)
        profile = _make_profile(user=user)
        doctor_repo = MagicMock()
        doctor_repo.get_by_user_id.return_value = profile
        headers, _ = _authorize_as(UserRole.doctor, doctor_repo=doctor_repo)

        response = client.get("/api/v1/doctors/me", headers=headers)

        assert response.status_code == 200
        assert response.json()["license_number"] == "LIC-1"

    def test_admin_cannot_read_doctors_me(self, client: TestClient) -> None:
        headers, _ = _authorize_as(UserRole.admin)
        response = client.get("/api/v1/doctors/me", headers=headers)
        assert response.status_code == 403

    def test_patient_cannot_read_doctors_me(self, client: TestClient) -> None:
        headers, _ = _authorize_as(UserRole.patient)
        response = client.get("/api/v1/doctors/me", headers=headers)
        assert response.status_code == 403

    def test_doctor_can_update_their_own_profile(self, client: TestClient) -> None:
        user = _make_user(id=1, role=UserRole.doctor)
        profile = _make_profile(user=user)
        doctor_repo = MagicMock()
        doctor_repo.get_by_user_id.return_value = profile
        headers, _ = _authorize_as(UserRole.doctor, doctor_repo=doctor_repo)

        response = client.patch("/api/v1/doctors/me", json={"bio": "Updated bio"}, headers=headers)

        assert response.status_code == 200
        assert response.json()["bio"] == "Updated bio"


class TestDoctorOnboardingIsAdminOnly:
    def test_admin_can_create_a_doctor_account(self, client: TestClient) -> None:
        user_repo = MagicMock()
        user_repo.username_exists.return_value = False
        user_repo.email_exists.return_value = False

        def _fake_create(instance: object) -> object:
            instance.id = 42
            instance.uuid = uuid_pkg.uuid4()
            instance.created_at = datetime.now(timezone.utc)
            return instance

        def _fake_db_add(instance: object) -> None:
            # DoctorService adds the DoctorProfile via `self._users.db.add(...)`
            # directly rather than a repository `.create()` (mirrors
            # register_patient's pattern) — a real session's flush would
            # populate these server-generated defaults; this mock must too.
            if getattr(instance, "uuid", None) is None:
                instance.uuid = uuid_pkg.uuid4()
            if getattr(instance, "created_at", None) is None:
                instance.created_at = datetime.now(timezone.utc)
            if getattr(instance, "id", None) is None:
                instance.id = 998

        user_repo.create.side_effect = _fake_create
        user_repo.db.add.side_effect = _fake_db_add
        doctor_repo = MagicMock()
        doctor_repo.license_number_exists.return_value = False
        headers, _ = _authorize_as(UserRole.admin, user_repo=user_repo, doctor_repo=doctor_repo)

        payload = {
            "full_name": "Dr. New",
            "username": "drnew",
            "email": "drnew@example.com",
            "password": "StrongPass123",
            "specialization": "Neurology",
            "license_number": "LIC-999",
        }
        response = client.post("/api/v1/doctors", json=payload, headers=headers)

        assert response.status_code == 201
        assert response.json()["specialization"] == "Neurology"

    def test_doctor_cannot_create_a_doctor_account(self, client: TestClient) -> None:
        headers, _ = _authorize_as(UserRole.doctor)
        payload = {
            "full_name": "Dr. New",
            "username": "drnew",
            "email": "drnew@example.com",
            "password": "StrongPass123",
            "specialization": "Neurology",
            "license_number": "LIC-999",
        }
        response = client.post("/api/v1/doctors", json=payload, headers=headers)
        assert response.status_code == 403

    def test_patient_cannot_create_a_doctor_account(self, client: TestClient) -> None:
        headers, _ = _authorize_as(UserRole.patient)
        response = client.post("/api/v1/doctors", json={}, headers=headers)
        assert response.status_code == 403
