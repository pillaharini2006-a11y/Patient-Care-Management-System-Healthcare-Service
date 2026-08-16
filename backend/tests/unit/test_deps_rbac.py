"""Unit tests for app.api.v1.deps — get_current_user and the require_role guards.

Dependency functions are called directly (bypassing FastAPI's `Depends()`
resolution machinery, which only matters inside a real request) — the
standard way to unit test a FastAPI dependency in isolation.
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from app.api.v1.deps import (
    get_current_user,
    require_admin,
    require_admin_or_doctor,
    require_doctor,
    require_patient,
    require_role,
)
from app.core.exceptions import AuthenticationError, PermissionDeniedError
from app.core.security import create_access_token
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
    return user


class TestGetCurrentUser:
    """`create_access_token`/`decode_access_token` here deliberately omit the
    `settings=` override (unlike tests/unit/test_security.py) — `get_current_user`
    always decodes with the process-wide cached settings, so tokens must be
    minted the same way for these tests to exercise the real code path."""

    def test_returns_the_user_for_a_valid_token(self) -> None:
        user = _make_user(id=1, role=UserRole.patient)
        repo = MagicMock()
        repo.get_by_id.return_value = user
        token = create_access_token(user_id=1, role="patient")

        result = get_current_user(token=token, user_repository=repo)

        assert result is user
        repo.get_by_id.assert_called_once_with(1)

    def test_raises_when_no_token_is_supplied(self) -> None:
        with pytest.raises(AuthenticationError):
            get_current_user(token=None, user_repository=MagicMock())

    def test_raises_for_a_malformed_token(self) -> None:
        with pytest.raises(AuthenticationError):
            get_current_user(token="not-a-real-jwt", user_repository=MagicMock())

    def test_raises_when_the_user_no_longer_exists(self) -> None:
        repo = MagicMock()
        repo.get_by_id.return_value = None
        token = create_access_token(user_id=404, role="patient")

        with pytest.raises(AuthenticationError):
            get_current_user(token=token, user_repository=repo)

    def test_raises_when_the_account_is_inactive(self) -> None:
        user = _make_user(id=1, role=UserRole.patient, is_active=False)
        repo = MagicMock()
        repo.get_by_id.return_value = user
        token = create_access_token(user_id=1, role="patient")

        with pytest.raises(AuthenticationError):
            get_current_user(token=token, user_repository=repo)


class TestRequireRoleMatrix:
    """Every guard must accept exactly its declared role(s) and reject every other."""

    @pytest.mark.parametrize(
        ("guard_roles", "caller_role", "should_pass"),
        [
            ((UserRole.admin,), UserRole.admin, True),
            ((UserRole.admin,), UserRole.doctor, False),
            ((UserRole.admin,), UserRole.patient, False),
            ((UserRole.doctor,), UserRole.doctor, True),
            ((UserRole.doctor,), UserRole.admin, False),
            ((UserRole.doctor,), UserRole.patient, False),
            ((UserRole.patient,), UserRole.patient, True),
            ((UserRole.patient,), UserRole.admin, False),
            ((UserRole.patient,), UserRole.doctor, False),
            ((UserRole.admin, UserRole.doctor), UserRole.admin, True),
            ((UserRole.admin, UserRole.doctor), UserRole.doctor, True),
            ((UserRole.admin, UserRole.doctor), UserRole.patient, False),
        ],
    )
    def test_role_matrix(
        self, guard_roles: tuple[UserRole, ...], caller_role: UserRole, should_pass: bool
    ) -> None:
        guard = require_role(*guard_roles)
        caller = _make_user(id=1, role=caller_role)

        if should_pass:
            assert guard(current_user=caller) is caller
        else:
            with pytest.raises(PermissionDeniedError):
                guard(current_user=caller)


class TestNamedRoleShortcuts:
    """The pre-built require_admin/require_doctor/require_patient/require_admin_or_doctor
    guards must behave identically to hand-rolled require_role(...) calls —
    they exist purely to prevent role-list typos across future modules."""

    def test_require_admin_accepts_admin_only(self) -> None:
        assert require_admin(current_user=_make_user(id=1, role=UserRole.admin))
        with pytest.raises(PermissionDeniedError):
            require_admin(current_user=_make_user(id=2, role=UserRole.doctor))
        with pytest.raises(PermissionDeniedError):
            require_admin(current_user=_make_user(id=3, role=UserRole.patient))

    def test_require_doctor_accepts_doctor_only(self) -> None:
        assert require_doctor(current_user=_make_user(id=1, role=UserRole.doctor))
        with pytest.raises(PermissionDeniedError):
            require_doctor(current_user=_make_user(id=2, role=UserRole.admin))

    def test_require_patient_accepts_patient_only(self) -> None:
        assert require_patient(current_user=_make_user(id=1, role=UserRole.patient))
        with pytest.raises(PermissionDeniedError):
            require_patient(current_user=_make_user(id=2, role=UserRole.admin))

    def test_require_admin_or_doctor_rejects_patient(self) -> None:
        assert require_admin_or_doctor(current_user=_make_user(id=1, role=UserRole.admin))
        assert require_admin_or_doctor(current_user=_make_user(id=2, role=UserRole.doctor))
        with pytest.raises(PermissionDeniedError):
            require_admin_or_doctor(current_user=_make_user(id=3, role=UserRole.patient))
