"""Integration tests for authorization across the real HTTP stack.

Uses FastAPI's `TestClient` against the actual `app` (real middleware,
routing, dependency resolution, and exception handlers) with only the
DB-touching repository dependency overridden — there is no reachable
PostgreSQL instance in this environment (see tests/conftest.py), so a mock
repository stands in for the one real database call `get_current_user`
makes (`user_repository.get_by_id`).

A temporary probe router is mounted for this module only, exposing one
endpoint per role guard. This mirrors exactly how a real domain router
will use `require_admin`/`require_doctor`/`require_patient`
(docs/AUTHORIZATION_GUIDE.md) — it exists only so the guards can be
exercised end to end before any real protected endpoint exists yet
(Module 8+).
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from fastapi import APIRouter, Depends
from fastapi.testclient import TestClient

from app.api.v1.deps import get_current_user, get_user_repository, require_admin, require_doctor, require_patient
from app.core.security import create_access_token
from app.main import app
from app.models.enums import UserRole
from app.models.user import User

_PROBE_PREFIX = "/__test_probe"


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


@pytest.fixture(scope="module", autouse=True)
def _mount_probe_router() -> None:
    """Mount one guarded endpoint per role, matching the real usage pattern."""
    router = APIRouter(prefix=_PROBE_PREFIX)

    @router.get("/admin-only")
    def admin_only(user: User = Depends(require_admin)) -> dict:
        return {"role": user.role.value}

    @router.get("/doctor-only")
    def doctor_only(user: User = Depends(require_doctor)) -> dict:
        return {"role": user.role.value}

    @router.get("/patient-only")
    def patient_only(user: User = Depends(require_patient)) -> dict:
        return {"role": user.role.value}

    @router.get("/any-authenticated")
    def any_authenticated(user: User = Depends(get_current_user)) -> dict:
        return {"role": user.role.value}

    app.include_router(router)


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


def _authorize_as(role: UserRole) -> tuple[dict[str, str], User]:
    """Build an Authorization header for a fresh in-memory user of `role`,
    and register the mock repository that will resolve it."""
    user = _make_user(id=1, role=role)
    repo = MagicMock()
    repo.get_by_id.return_value = user
    app.dependency_overrides[get_user_repository] = lambda: repo
    token = create_access_token(user_id=1, role=role.value)
    return {"Authorization": f"Bearer {token}"}, user


class TestRoleMatrixEndToEnd:
    """Every (guard, caller role) combination, exercised over real HTTP."""

    @pytest.mark.parametrize(
        ("path", "role", "expected_status"),
        [
            (f"{_PROBE_PREFIX}/admin-only", UserRole.admin, 200),
            (f"{_PROBE_PREFIX}/admin-only", UserRole.doctor, 403),
            (f"{_PROBE_PREFIX}/admin-only", UserRole.patient, 403),
            (f"{_PROBE_PREFIX}/doctor-only", UserRole.doctor, 200),
            (f"{_PROBE_PREFIX}/doctor-only", UserRole.admin, 403),
            (f"{_PROBE_PREFIX}/doctor-only", UserRole.patient, 403),
            (f"{_PROBE_PREFIX}/patient-only", UserRole.patient, 200),
            (f"{_PROBE_PREFIX}/patient-only", UserRole.admin, 403),
            (f"{_PROBE_PREFIX}/patient-only", UserRole.doctor, 403),
            (f"{_PROBE_PREFIX}/any-authenticated", UserRole.admin, 200),
            (f"{_PROBE_PREFIX}/any-authenticated", UserRole.doctor, 200),
            (f"{_PROBE_PREFIX}/any-authenticated", UserRole.patient, 200),
        ],
    )
    def test_role_matrix(self, client: TestClient, path: str, role: UserRole, expected_status: int) -> None:
        headers, _ = _authorize_as(role)
        try:
            response = client.get(path, headers=headers)
            assert response.status_code == expected_status
            if expected_status == 403:
                body = response.json()
                assert body["error"]["code"] == "PERMISSION_DENIED"
                assert "request_id" in body["error"]
        finally:
            app.dependency_overrides.clear()


class TestAuthenticationEnvelope:
    """401 behavior and the shared error envelope, over real HTTP."""

    def test_missing_token_is_401_with_the_shared_envelope(self, client: TestClient) -> None:
        response = client.get(f"{_PROBE_PREFIX}/any-authenticated")
        assert response.status_code == 401
        body = response.json()
        assert body["error"]["code"] == "AUTHENTICATION_ERROR"
        assert "request_id" in body["error"]

    def test_malformed_bearer_token_is_401(self, client: TestClient) -> None:
        response = client.get(f"{_PROBE_PREFIX}/any-authenticated", headers={"Authorization": "Bearer garbage"})
        assert response.status_code == 401

    def test_role_guarded_route_is_401_before_403_when_unauthenticated(self, client: TestClient) -> None:
        """No token at all must fail authentication, not authorization —
        a caller with no identity can't be evaluated against a role."""
        response = client.get(f"{_PROBE_PREFIX}/admin-only")
        assert response.status_code == 401


class TestRealAuthRoutesRespectTheSamePattern:
    """Sanity-checks the *actual* `/api/v1/auth/*` routes follow the same
    public-vs-protected split documented in docs/AUTHORIZATION_GUIDE.md."""

    def test_register_does_not_require_authentication(self, client: TestClient) -> None:
        response = client.post("/api/v1/auth/register", json={})
        assert response.status_code == 422  # validation, not 401

    def test_login_does_not_require_authentication(self, client: TestClient) -> None:
        response = client.post("/api/v1/auth/login", json={})
        assert response.status_code == 422  # validation, not 401

    def test_me_requires_authentication(self, client: TestClient) -> None:
        response = client.get("/api/v1/auth/me")
        assert response.status_code == 401

    def test_change_password_requires_authentication(self, client: TestClient) -> None:
        # A well-formed body, so only the missing-auth dependency can fail —
        # an empty body would ambiguously fail validation (422) instead.
        response = client.post(
            "/api/v1/auth/change-password",
            json={"current_password": "whatever123", "new_password": "whatever1234"},
        )
        assert response.status_code == 401

    def test_logout_all_requires_authentication(self, client: TestClient) -> None:
        response = client.post("/api/v1/auth/logout-all")
        assert response.status_code == 401
