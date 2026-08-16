"""Unit tests for UserService — repositories are mocked, no database required.

Verifies the Module 8 business rules: admin-account creation (+ its
uniqueness checks), partial updates, self-deactivation prevention, session
revocation on deactivation, and activity-log entries for each mutation.
"""

from __future__ import annotations

import uuid as uuid_pkg
from unittest.mock import MagicMock

import pytest

from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.core.security import hash_password, verify_password
from app.models.enums import ActivityType, UserRole
from app.models.user import User
from app.schemas.user import AdminAccountCreateRequest, UserUpdateRequest
from app.services.user_service import UserService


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
    user.uuid = defaults.pop("uuid", uuid_pkg.uuid4())
    return user


@pytest.fixture
def repos() -> dict[str, MagicMock]:
    """Mocked repositories, one per UserService dependency."""
    mocks = {"users": MagicMock(), "refresh_tokens": MagicMock(), "activity_logs": MagicMock()}

    def _fake_create(instance: object) -> object:
        if getattr(instance, "id", None) is None:
            instance.id = 999
        return instance

    mocks["users"].create.side_effect = _fake_create
    mocks["users"].username_exists.return_value = False
    mocks["users"].email_exists.return_value = False
    return mocks


@pytest.fixture
def service(repos: dict[str, MagicMock]) -> UserService:
    return UserService(
        user_repository=repos["users"],
        refresh_token_repository=repos["refresh_tokens"],
        activity_log_repository=repos["activity_logs"],
    )


class TestListUsers:
    def test_delegates_to_repository_list_filtered(self, service: UserService, repos: dict[str, MagicMock]) -> None:
        repos["users"].list_filtered.return_value = ([], 0)

        result = service.list_users(role=UserRole.doctor, is_active=True, search="jane", limit=20, offset=0)

        assert result == ([], 0)
        repos["users"].list_filtered.assert_called_once_with(
            role=UserRole.doctor, is_active=True, search="jane", limit=20, offset=0
        )


class TestGetUser:
    def test_returns_the_matching_user(self, service: UserService, repos: dict[str, MagicMock]) -> None:
        user = _make_user()
        repos["users"].get_by_uuid.return_value = user

        assert service.get_user(user.uuid) is user

    def test_raises_not_found_for_unknown_uuid(self, service: UserService, repos: dict[str, MagicMock]) -> None:
        repos["users"].get_by_uuid.return_value = None
        with pytest.raises(NotFoundError):
            service.get_user(uuid_pkg.uuid4())


class TestCreateAdminAccount:
    def _payload(self, **overrides: object) -> AdminAccountCreateRequest:
        defaults = dict(
            full_name="Ada Admin",
            username="adaadmin",
            email="ada@example.com",
            password="StrongPass123",
            department=None,
            phone=None,
        )
        defaults.update(overrides)
        return AdminAccountCreateRequest(**defaults)

    def test_creates_user_with_admin_role_and_hashed_password(
        self, service: UserService, repos: dict[str, MagicMock]
    ) -> None:
        user = service.create_admin_account(self._payload())

        assert user.role == UserRole.admin
        assert user.hashed_password != "StrongPass123"
        assert verify_password("StrongPass123", user.hashed_password)
        repos["users"].db.add.assert_called_once()
        repos["users"].db.commit.assert_called_once()

    def test_rejects_duplicate_username(self, service: UserService, repos: dict[str, MagicMock]) -> None:
        repos["users"].username_exists.return_value = True
        with pytest.raises(ConflictError):
            service.create_admin_account(self._payload())

    def test_rejects_duplicate_email(self, service: UserService, repos: dict[str, MagicMock]) -> None:
        repos["users"].email_exists.return_value = True
        with pytest.raises(ConflictError):
            service.create_admin_account(self._payload())


class TestUpdateUser:
    def test_applies_only_the_provided_fields(self, service: UserService, repos: dict[str, MagicMock]) -> None:
        user = _make_user(full_name="Old Name", email="old@example.com")
        repos["users"].get_by_uuid.return_value = user

        updated = service.update_user(user.uuid, UserUpdateRequest(full_name="New Name"))

        assert updated.full_name == "New Name"
        assert updated.email == "old@example.com"
        repos["activity_logs"].record.assert_called_once_with(user_id=user.id, activity_type=ActivityType.profile_update)

    def test_rejects_email_already_used_by_another_account(
        self, service: UserService, repos: dict[str, MagicMock]
    ) -> None:
        user = _make_user(email="old@example.com")
        repos["users"].get_by_uuid.return_value = user
        repos["users"].email_exists.return_value = True

        with pytest.raises(ConflictError):
            service.update_user(user.uuid, UserUpdateRequest(email="taken@example.com"))

    def test_allows_setting_email_to_its_own_current_value(
        self, service: UserService, repos: dict[str, MagicMock]
    ) -> None:
        user = _make_user(email="same@example.com")
        repos["users"].get_by_uuid.return_value = user
        repos["users"].email_exists.return_value = True  # would only ever match `user` itself here

        updated = service.update_user(user.uuid, UserUpdateRequest(email="same@example.com"))
        assert updated.email == "same@example.com"

    def test_raises_not_found_for_unknown_uuid(self, service: UserService, repos: dict[str, MagicMock]) -> None:
        repos["users"].get_by_uuid.return_value = None
        with pytest.raises(NotFoundError):
            service.update_user(uuid_pkg.uuid4(), UserUpdateRequest(full_name="X"))


class TestDeactivateUser:
    def test_deactivates_and_revokes_sessions(self, service: UserService, repos: dict[str, MagicMock]) -> None:
        admin = _make_user(id=1, role=UserRole.admin)
        target = _make_user(id=2, role=UserRole.doctor)
        repos["users"].get_by_uuid.return_value = target

        result = service.deactivate_user(target.uuid, current_user=admin)

        assert result.is_active is False
        repos["refresh_tokens"].revoke_all_for_user.assert_called_once_with(target.id)
        repos["activity_logs"].record.assert_called_once_with(
            user_id=target.id, activity_type=ActivityType.account_deactivated
        )

    def test_admin_cannot_deactivate_their_own_account(
        self, service: UserService, repos: dict[str, MagicMock]
    ) -> None:
        admin = _make_user(id=1, role=UserRole.admin)
        repos["users"].get_by_uuid.return_value = admin

        with pytest.raises(ValidationError):
            service.deactivate_user(admin.uuid, current_user=admin)

        repos["refresh_tokens"].revoke_all_for_user.assert_not_called()

    def test_raises_not_found_for_unknown_uuid(self, service: UserService, repos: dict[str, MagicMock]) -> None:
        admin = _make_user(id=1, role=UserRole.admin)
        repos["users"].get_by_uuid.return_value = None
        with pytest.raises(NotFoundError):
            service.deactivate_user(uuid_pkg.uuid4(), current_user=admin)


class TestReactivateUser:
    def test_reactivates_the_account(self, service: UserService, repos: dict[str, MagicMock]) -> None:
        admin = _make_user(id=1, role=UserRole.admin)
        target = _make_user(id=2, role=UserRole.doctor, is_active=False)
        repos["users"].get_by_uuid.return_value = target

        result = service.reactivate_user(target.uuid, current_user=admin)

        assert result.is_active is True
        repos["activity_logs"].record.assert_called_once_with(
            user_id=target.id, activity_type=ActivityType.account_reactivated
        )

    def test_raises_not_found_for_unknown_uuid(self, service: UserService, repos: dict[str, MagicMock]) -> None:
        admin = _make_user(id=1, role=UserRole.admin)
        repos["users"].get_by_uuid.return_value = None
        with pytest.raises(NotFoundError):
            service.reactivate_user(uuid_pkg.uuid4(), current_user=admin)
