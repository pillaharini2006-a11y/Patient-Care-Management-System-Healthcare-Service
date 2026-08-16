"""Unit tests for NotificationService — repositories mocked, no database required."""

from __future__ import annotations

import uuid as uuid_pkg
from datetime import datetime, timezone
from unittest.mock import MagicMock

import pytest

from app.core.exceptions import NotFoundError, PermissionDeniedError
from app.models.enums import NotificationType, UserRole
from app.models.notification import Notification
from app.models.user import User
from app.services.notification_service import NotificationService


def _user(*, id: int, role: UserRole) -> User:
    u = User(full_name="Test", username=f"u{id}", email=f"u{id}@x.com", hashed_password="x", role=role, is_active=True)
    u.id = id
    u.uuid = uuid_pkg.uuid4()
    return u


def _notification(*, id: int, user_id: int) -> Notification:
    n = Notification(user_id=user_id, type=NotificationType.system_alert, title="Hi", message="Hello")
    n.id = id
    n.uuid = uuid_pkg.uuid4()
    n.is_read = False
    n.read_at = None
    n.created_at = datetime.now(timezone.utc)
    return n


@pytest.fixture
def repos() -> dict[str, MagicMock]:
    mocks = {"notifications": MagicMock(), "users": MagicMock()}

    def _fake_create(instance):
        instance.id = 999
        instance.uuid = uuid_pkg.uuid4()
        instance.is_read = False
        instance.read_at = None
        instance.created_at = datetime.now(timezone.utc)
        return instance

    mocks["notifications"].create.side_effect = _fake_create
    return mocks


@pytest.fixture
def service(repos: dict[str, MagicMock]) -> NotificationService:
    return NotificationService(notification_repository=repos["notifications"], user_repository=repos["users"])


class TestMarkRead:
    def test_owner_can_mark_read(self, service, repos) -> None:
        user = _user(id=1, role=UserRole.patient)
        notification = _notification(id=1, user_id=1)
        repos["notifications"].get_by_uuid.return_value = notification

        result = service.mark_read(notification.uuid, current_user=user)
        assert result.is_read is True
        assert result.read_at is not None

    def test_non_owner_cannot_mark_read(self, service, repos) -> None:
        other_user = _user(id=2, role=UserRole.patient)
        notification = _notification(id=1, user_id=1)
        repos["notifications"].get_by_uuid.return_value = notification

        with pytest.raises(PermissionDeniedError):
            service.mark_read(notification.uuid, current_user=other_user)

    def test_raises_not_found_for_unknown_uuid(self, service, repos) -> None:
        repos["notifications"].get_by_uuid.return_value = None
        with pytest.raises(NotFoundError):
            service.mark_read(uuid_pkg.uuid4(), current_user=_user(id=1, role=UserRole.patient))


class TestCreateSystemAlert:
    def test_admin_can_alert_a_known_user(self, service, repos) -> None:
        target = _user(id=2, role=UserRole.patient)
        repos["users"].get_by_uuid.return_value = target

        notification = service.create_system_alert(target.uuid, title="Maintenance", message="Downtime tonight")
        assert notification.title == "Maintenance"
        repos["notifications"].db.commit.assert_called_once()

    def test_raises_not_found_for_unknown_user(self, service, repos) -> None:
        repos["users"].get_by_uuid.return_value = None
        with pytest.raises(NotFoundError):
            service.create_system_alert(uuid_pkg.uuid4(), title="x", message="y")
