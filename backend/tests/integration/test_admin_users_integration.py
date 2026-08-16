"""Integration tests for the /admin/users endpoints (Module 8) over the real
HTTP stack — real middleware, routing, dependency resolution, and exception
handlers, with only the DB-touching repositories overridden (no reachable
PostgreSQL instance in this environment; see tests/conftest.py).

Also re-verifies (per docs/AUTHORIZATION_GUIDE.md §5's checklist) that the
whole `/admin` router is unreachable by non-admin roles — this is the
first real router built on top of Module 7's `require_admin` guard, so
this is the guard's first end-to-end exercise against production routes
rather than the temporary probe router Module 7 used.
"""

from __future__ import annotations

import uuid as uuid_pkg
from datetime import datetime, timezone
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from app.api.v1.deps import get_refresh_token_repository, get_user_activity_log_repository, get_user_repository
from app.core.security import create_access_token
from app.main import app
from app.models.enums import UserRole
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
    # `created_at` is a DB `server_default` — never populated on an
    # in-memory instance that's never been flushed, but `UserPublic`
    # requires it (a real row always has one), so tests must set it.
    user.created_at = datetime.now(timezone.utc)
    return user


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


@pytest.fixture(autouse=True)
def _clear_overrides():
    yield
    app.dependency_overrides.clear()


def _authorize_as(role: UserRole, *, user_repo: MagicMock | None = None) -> tuple[dict[str, str], User]:
    """Build an Authorization header for a fresh in-memory user of `role`,
    and register the mock repositories the admin router depends on."""
    caller = _make_user(id=1, role=role)
    repo = user_repo or MagicMock()
    repo.get_by_id.return_value = caller
    app.dependency_overrides[get_user_repository] = lambda: repo
    app.dependency_overrides[get_refresh_token_repository] = lambda: MagicMock()
    app.dependency_overrides[get_user_activity_log_repository] = lambda: MagicMock()
    token = create_access_token(user_id=1, role=role.value)
    return {"Authorization": f"Bearer {token}"}, caller


class TestAdminRouterRoleGuard:
    """`require_admin` on the router, exercised against the real /admin/users route."""

    def test_admin_may_list_users(self, client: TestClient) -> None:
        repo = MagicMock()
        repo.list_filtered.return_value = ([], 0)
        headers, _ = _authorize_as(UserRole.admin, user_repo=repo)

        response = client.get("/api/v1/admin/users", headers=headers)
        assert response.status_code == 200

    def test_doctor_is_forbidden(self, client: TestClient) -> None:
        headers, _ = _authorize_as(UserRole.doctor)
        response = client.get("/api/v1/admin/users", headers=headers)
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "PERMISSION_DENIED"

    def test_patient_is_forbidden(self, client: TestClient) -> None:
        headers, _ = _authorize_as(UserRole.patient)
        response = client.get("/api/v1/admin/users", headers=headers)
        assert response.status_code == 403

    def test_unauthenticated_is_401(self, client: TestClient) -> None:
        response = client.get("/api/v1/admin/users")
        assert response.status_code == 401


class TestListUsers:
    def test_returns_the_paginated_envelope_shape(self, client: TestClient) -> None:
        repo = MagicMock()
        target = _make_user(id=2, role=UserRole.patient)
        repo.list_filtered.return_value = ([target], 1)
        headers, _ = _authorize_as(UserRole.admin, user_repo=repo)

        response = client.get("/api/v1/admin/users?limit=10&offset=0", headers=headers)

        assert response.status_code == 200
        body = response.json()
        assert body["total"] == 1
        assert body["limit"] == 10
        assert body["offset"] == 0
        assert len(body["items"]) == 1
        assert body["items"][0]["username"] == "user2"
        assert "hashed_password" not in body["items"][0]

    def test_limit_is_bounded_by_query_validation(self, client: TestClient) -> None:
        headers, _ = _authorize_as(UserRole.admin)
        response = client.get("/api/v1/admin/users?limit=1000", headers=headers)
        assert response.status_code == 422


class TestGetUser:
    def test_returns_404_for_unknown_uuid(self, client: TestClient) -> None:
        repo = MagicMock()
        repo.get_by_uuid.return_value = None
        headers, _ = _authorize_as(UserRole.admin, user_repo=repo)

        response = client.get(f"/api/v1/admin/users/{uuid_pkg.uuid4()}", headers=headers)
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "NOT_FOUND"


class TestCreateAdminAccount:
    def test_creates_and_returns_201(self, client: TestClient) -> None:
        repo = MagicMock()
        repo.username_exists.return_value = False
        repo.email_exists.return_value = False

        def _fake_create(instance: object) -> object:
            instance.id = 42
            instance.uuid = uuid_pkg.uuid4()
            instance.created_at = datetime.now(timezone.utc)
            return instance

        repo.create.side_effect = _fake_create
        headers, _ = _authorize_as(UserRole.admin, user_repo=repo)

        payload = {
            "full_name": "New Admin",
            "username": "newadmin",
            "email": "newadmin@example.com",
            "password": "StrongPass123",
        }
        response = client.post("/api/v1/admin/users", json=payload, headers=headers)

        assert response.status_code == 201
        assert response.json()["role"] == "admin"

    def test_rejects_weak_password_before_reaching_the_service(self, client: TestClient) -> None:
        headers, _ = _authorize_as(UserRole.admin)
        payload = {"full_name": "New Admin", "username": "newadmin", "email": "newadmin@example.com", "password": "x"}
        response = client.post("/api/v1/admin/users", json=payload, headers=headers)
        assert response.status_code == 422


class TestDeactivateUser:
    def test_admin_cannot_deactivate_themselves(self, client: TestClient) -> None:
        repo = MagicMock()
        headers, caller = _authorize_as(UserRole.admin, user_repo=repo)
        repo.get_by_uuid.return_value = caller

        response = client.post(f"/api/v1/admin/users/{caller.uuid}/deactivate", headers=headers)

        assert response.status_code == 422
        assert response.json()["error"]["code"] == "VALIDATION_ERROR"

    def test_admin_can_deactivate_another_account(self, client: TestClient) -> None:
        repo = MagicMock()
        headers, _ = _authorize_as(UserRole.admin, user_repo=repo)
        target = _make_user(id=2, role=UserRole.doctor)
        repo.get_by_uuid.return_value = target

        response = client.post(f"/api/v1/admin/users/{target.uuid}/deactivate", headers=headers)

        assert response.status_code == 200
        assert response.json()["is_active"] is False
