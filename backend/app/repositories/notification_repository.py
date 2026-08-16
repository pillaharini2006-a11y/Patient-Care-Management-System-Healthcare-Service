"""Data access for `Notification` (Module 17)."""

from __future__ import annotations

import uuid as uuid_pkg
from datetime import datetime, timezone

from sqlalchemy import func, select, update

from app.models.notification import Notification
from app.repositories.base import BaseRepository


class NotificationRepository(BaseRepository[Notification]):
    model = Notification

    def get_by_uuid(self, notification_uuid: uuid_pkg.UUID) -> Notification | None:
        stmt = select(Notification).where(Notification.uuid == notification_uuid)
        return self.db.execute(stmt).scalar_one_or_none()

    def list_for_user(self, *, user_id: int, unread_only: bool, limit: int, offset: int) -> tuple[list[Notification], int]:
        conditions = [Notification.user_id == user_id]
        if unread_only:
            conditions.append(Notification.is_read.is_(False))

        count_stmt = select(func.count(Notification.id)).where(*conditions)
        page_stmt = select(Notification).where(*conditions).order_by(Notification.created_at.desc()).limit(limit).offset(offset)

        total = self.db.execute(count_stmt).scalar_one()
        items = list(self.db.execute(page_stmt).scalars().all())
        return items, total

    def unread_count(self, *, user_id: int) -> int:
        stmt = select(func.count(Notification.id)).where(Notification.user_id == user_id, Notification.is_read.is_(False))
        return self.db.execute(stmt).scalar_one()

    def mark_all_read(self, *, user_id: int) -> int:
        now = datetime.now(timezone.utc)
        stmt = (
            update(Notification)
            .where(Notification.user_id == user_id, Notification.is_read.is_(False))
            .values(is_read=True, read_at=now)
        )
        result = self.db.execute(stmt)
        self.db.flush()
        return result.rowcount or 0
