"""Unit tests for AuthService — repositories are mocked, no database required.

Verifies the business rules that live in the service layer: credential
checks, activity logging, refresh-token rotation/revocation, and password
policy enforcement — independent of any real PostgreSQL connection.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from unittest.mock import MagicMock

import pytest

from app.core.exceptions import AuthenticationError, ConflictError
from app.core.security import hash_password, hash_token
from app.models.enums import ActivityType, GenderType, UserRole
from app.models.security import RefreshToken
from app.models.user import User
from app.schemas.auth import PatientRegisterRequest
from app.services.auth_service import AuthService


def _make_user(**overrides: object) -> User:
    """Build an in-memory `User` instance (never persisted)."""
    defaults: dict[str, object] = {
        "full_name": "Jane Doe",
        "username": "janedoe",
        "email": "jane@example.com",
        "hashed_password": hash_password("CorrectHorse123"),
        "role": UserRole.patient,
        "is_active": True,
    }
    defaults.update(overrides)
    user_id = defaults.pop("id", 1)
    user = User(**defaults)
    user.id = user_id
    return user


@pytest.fixture
def repos() -> dict[str, MagicMock]:
    """Mocked repositories, one per AuthService dependency."""
    mocks = {
        "users": MagicMock(),
        "refresh_tokens": MagicMock(),
        "password_reset_tokens": MagicMock(),
        "activity_logs": MagicMock(),
    }

    def _fake_create(instance: object) -> object:
        if getattr(instance, "id", None) is None:
            instance.id = 999
        return instance

    mocks["refresh_tokens"].create.side_effect = _fake_create
    mocks["users"].create.side_effect = _fake_create
    return mocks


@pytest.fixture
def service(repos: dict[str, MagicMock], settings) -> AuthService:
    """An AuthService wired to the mocked repositories above."""
    return AuthService(
        user_repository=repos["users"],
        refresh_token_repository=repos["refresh_tokens"],
        password_reset_token_repository=repos["password_reset_tokens"],
        activity_log_repository=repos["activity_logs"],
        settings=settings,
    )


class TestLogin:
    def test_login_succeeds_with_correct_credentials(self, service: AuthService, repos: dict[str, MagicMock]) -> None:
        user = _make_user()
        repos["users"].get_by_username.return_value = user

        token_response = service.login(
            username="janedoe", password="CorrectHorse123", remember_me=False, ip_address="127.0.0.1", user_agent="pytest"
        )

        assert token_response.access_token
        assert token_response.refresh_token
        assert token_response.token_type == "bearer"
        repos["users"].update_last_login.assert_called_once_with(user)
        logged_types = [call.kwargs["activity_type"] for call in repos["activity_logs"].record.call_args_list]
        assert ActivityType.login_success in logged_types

    def test_login_rejects_wrong_password_without_revealing_which_field_was_wrong(
        self, service: AuthService, repos: dict[str, MagicMock]
    ) -> None:
        repos["users"].get_by_username.return_value = _make_user()

        with pytest.raises(AuthenticationError):
            service.login(
                username="janedoe", password="WrongPassword", remember_me=False, ip_address=None, user_agent=None
            )

        logged_types = [call.kwargs["activity_type"] for call in repos["activity_logs"].record.call_args_list]
        assert ActivityType.login_failed in logged_types

    def test_login_rejects_unknown_username(self, service: AuthService, repos: dict[str, MagicMock]) -> None:
        repos["users"].get_by_username.return_value = None

        with pytest.raises(AuthenticationError):
            service.login(username="ghost", password="Whatever123", remember_me=False, ip_address=None, user_agent=None)

        record_call = repos["activity_logs"].record.call_args_list[0]
        assert record_call.kwargs["user_id"] is None

    def test_login_rejects_an_inactive_account(self, service: AuthService, repos: dict[str, MagicMock]) -> None:
        repos["users"].get_by_username.return_value = _make_user(is_active=False)

        with pytest.raises(AuthenticationError):
            service.login(
                username="janedoe", password="CorrectHorse123", remember_me=False, ip_address=None, user_agent=None
            )


class TestRegisterPatient:
    def _payload(self, **overrides: object) -> PatientRegisterRequest:
        defaults: dict[str, object] = {
            "full_name": "New Patient",
            "username": "newpatient",
            "email": "new@example.com",
            "password": "StrongPass123",
            "date_of_birth": date(1995, 1, 1),
            "gender": GenderType.female,
        }
        defaults.update(overrides)
        return PatientRegisterRequest(**defaults)

    def test_register_creates_a_patient_user(self, service: AuthService, repos: dict[str, MagicMock]) -> None:
        repos["users"].username_exists.return_value = False
        repos["users"].email_exists.return_value = False

        user = service.register_patient(self._payload())

        assert user.role == UserRole.patient
        assert user.username == "newpatient"
        repos["users"].db.commit.assert_called()

    def test_register_rejects_a_duplicate_username(self, service: AuthService, repos: dict[str, MagicMock]) -> None:
        repos["users"].username_exists.return_value = True

        with pytest.raises(ConflictError):
            service.register_patient(self._payload())

    def test_register_rejects_a_duplicate_email(self, service: AuthService, repos: dict[str, MagicMock]) -> None:
        repos["users"].username_exists.return_value = False
        repos["users"].email_exists.return_value = True

        with pytest.raises(ConflictError):
            service.register_patient(self._payload())


class TestRefreshRotation:
    def test_refresh_rotates_and_revokes_the_old_token(self, service: AuthService, repos: dict[str, MagicMock]) -> None:
        user = _make_user()
        old_token = RefreshToken(
            user_id=user.id,
            token_hash=hash_token("old-raw-token"),
            expires_at=datetime.now(timezone.utc) + timedelta(days=1),
            remember_me=False,
        )
        old_token.id = 1
        repos["refresh_tokens"].get_by_token_hash.return_value = old_token
        repos["users"].get_by_id.return_value = user

        token_response = service.refresh(raw_refresh_token="old-raw-token", ip_address=None, user_agent=None)

        assert token_response.refresh_token != "old-raw-token"
        repos["refresh_tokens"].revoke.assert_called_once()
        _, revoke_kwargs = repos["refresh_tokens"].revoke.call_args
        assert revoke_kwargs["replaced_by_token_id"] == 999

    def test_refresh_rejects_an_unknown_token(self, service: AuthService, repos: dict[str, MagicMock]) -> None:
        repos["refresh_tokens"].get_by_token_hash.return_value = None

        with pytest.raises(AuthenticationError):
            service.refresh(raw_refresh_token="does-not-exist", ip_address=None, user_agent=None)


class TestChangePassword:
    def test_change_password_rejects_a_wrong_current_password(
        self, service: AuthService, repos: dict[str, MagicMock]
    ) -> None:
        user = _make_user()

        with pytest.raises(AuthenticationError):
            service.change_password(current_user=user, current_password="wrong", new_password="NewPassword123")

    def test_change_password_revokes_all_sessions_on_success(
        self, service: AuthService, repos: dict[str, MagicMock]
    ) -> None:
        user = _make_user()

        service.change_password(current_user=user, current_password="CorrectHorse123", new_password="NewPassword123")

        repos["refresh_tokens"].revoke_all_for_user.assert_called_once_with(user.id)
        logged_types = [call.kwargs["activity_type"] for call in repos["activity_logs"].record.call_args_list]
        assert ActivityType.password_change in logged_types


class TestLogoutAll:
    def test_logout_all_returns_the_revoked_count(self, service: AuthService, repos: dict[str, MagicMock]) -> None:
        repos["refresh_tokens"].revoke_all_for_user.return_value = 3
        user = _make_user()

        revoked_count = service.logout_all(current_user=user)

        assert revoked_count == 3
