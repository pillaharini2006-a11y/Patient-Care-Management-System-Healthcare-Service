"""Data access for `UserActivityLog` — auth/session security telemetry.

Distinct from `AuditLog` (PHI/clinical-data mutation trail): per
DATABASE_DESIGN.md §2, `user_activity_logs` is where login, logout,
password-change, password-reset, and account-status events are recorded —
queried by `(user_id, created_at)`, not by clinical entity.
"""

from __future__ import annotations

from app.models.audit import UserActivityLog
from app.models.enums import ActivityType
from app.repositories.base import BaseRepository


class UserActivityLogRepository(BaseRepository[UserActivityLog]):
    """Repository for the append-only `user_activity_logs` table."""

    model = UserActivityLog

    def record(
        self,
        *,
        user_id: int | None,
        activity_type: ActivityType,
        ip_address: str | None = None,
        user_agent: str | None = None,
        device_info: str | None = None,
    ) -> UserActivityLog:
        """Append one activity log entry.

        Args:
            user_id: The acting user's internal id, or None if the actor
                could not be resolved (e.g. login attempt for an unknown
                username — the event is still worth recording).
            activity_type: The kind of event (`ActivityType` enum).
            ip_address: Caller's IP address, if available.
            user_agent: Caller's `User-Agent` header, if available.
            device_info: Additional client/device metadata, if available.

        Returns:
            The persisted `UserActivityLog` row.
        """
        entry = UserActivityLog(
            user_id=user_id,
            activity_type=activity_type,
            ip_address=ip_address,
            user_agent=user_agent,
            device_info=device_info,
        )
        return self.create(entry)
