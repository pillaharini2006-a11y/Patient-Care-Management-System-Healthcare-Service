"""Notification business logic (Module 17).

`create_for_user` is used both by the admin-only system-alert endpoint and
(as a plain method call, not a new HTTP surface) by other services that
want to notify a user of an event — e.g. `AppointmentService` calling it
after booking/cancelling. Kept here as the single place a `Notification`
row is ever constructed.
"""

from __future__ import annotations

import uuid as uuid_pkg
from datetime import datetime, timezone

from app.core.authorization import ensure_owner
from app.core.exceptions import NotFoundError
from app.core.logging import get_logger
from app.models.enums import NotificationType
from app.models.notification import Notification
from app.models.user import User
from app.repositories.notification_repository import NotificationRepository
from app.repositories.user_repository import UserRepository

logger = get_logger(__name__)


class NotificationService:
    def __init__(self, *, notification_repository: NotificationRepository, user_repository: UserRepository) -> None:
        self._notifications = notification_repository
        self._users = user_repository

    def create_for_user(
        self, *, user_id: int, notification_type: NotificationType, title: str, message: str, related_appointment_id: int | None = None
    ) -> Notification:
        notification = Notification(
            user_id=user_id, type=notification_type, title=title, message=message, related_appointment_id=related_appointment_id
        )
        created = self._notifications.create(notification)
        logger.info("notification_created", notification_id=created.id, user_id=user_id, type=notification_type.value)
        return created

    def create_system_alert(self, target_user_uuid: uuid_pkg.UUID, *, title: str, message: str) -> Notification:
        target_user = self._users.get_by_uuid(target_user_uuid)
        if target_user is None:
            raise NotFoundError("User not found")
        notification = self.create_for_user(
            user_id=target_user.id, notification_type=NotificationType.system_alert, title=title, message=message
        )
        self._notifications.db.commit()
        return notification

    def list_mine(self, *, current_user: User, unread_only: bool, limit: int, offset: int) -> tuple[list[Notification], int]:
        return self._notifications.list_for_user(user_id=current_user.id, unread_only=unread_only, limit=limit, offset=offset)

    def unread_count(self, *, current_user: User) -> int:
        return self._notifications.unread_count(user_id=current_user.id)

    def mark_read(self, notification_uuid: uuid_pkg.UUID, *, current_user: User) -> Notification:
        notification = self._notifications.get_by_uuid(notification_uuid)
        if notification is None:
            raise NotFoundError("Notification not found")
        ensure_owner(
            current_user=current_user,
            resource_owner_user_id=notification.user_id,
            resource_type="notification",
            resource_id=notification.id,
        )
        notification.is_read = True
        notification.read_at = datetime.now(timezone.utc)
        self._notifications.db.commit()
        return notification

    def mark_all_read(self, *, current_user: User) -> int:
        count = self._notifications.mark_all_read(user_id=current_user.id)
        self._notifications.db.commit()
        return count
