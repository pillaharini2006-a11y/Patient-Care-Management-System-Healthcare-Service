"""Notification DTOs (Module 17)."""

from __future__ import annotations

import uuid as uuid_pkg
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import NotificationType
from app.models.notification import Notification


class NotificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid_pkg.UUID
    type: NotificationType
    title: str
    message: str
    is_read: bool
    read_at: datetime | None
    created_at: datetime

    @classmethod
    def from_model(cls, notification: Notification) -> "NotificationOut":
        return cls(
            id=notification.uuid,
            type=notification.type,
            title=notification.title,
            message=notification.message,
            is_read=notification.is_read,
            read_at=notification.read_at,
            created_at=notification.created_at,
        )


class SystemNotificationCreateRequest(BaseModel):
    """Admin-only broadcast/targeted system alert."""

    user_id: uuid_pkg.UUID
    title: str = Field(min_length=1, max_length=200)
    message: str = Field(min_length=1)
