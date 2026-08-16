from datetime import datetime

from sqlalchemy import JSON, BigInteger, DateTime, ForeignKey, Index, String, func
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.enums import ActivityType, AuditActionType
from app.models.mixins import PKMixin


class AuditLog(PKMixin, Base):
    """Append-only PHI access/mutation trail — never updated or deleted by
    the application. See ARCHITECTURE.md §9. Partition by created_at once
    volume justifies it (see DATABASE_DESIGN.md Future Scalability)."""

    __tablename__ = "audit_logs"
    __table_args__ = (
        Index("ix_audit_logs_entity_type_entity_id", "entity_type", "entity_id"),
        Index("ix_audit_logs_user_id_created_at", "user_id", "created_at"),
    )

    user_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="SET NULL"))
    action: Mapped[AuditActionType] = mapped_column(SAEnum(AuditActionType, name="audit_action_type"), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(100), nullable=False)
    entity_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    # JSON (dialect-agnostic), not JSONB — MySQL 5.7.8+/8.0 has a native
    # JSON column type but no binary-JSONB variant; SQLAlchemy's generic
    # `JSON` renders to it directly on MySQL (and to `JSON` on PostgreSQL
    # too, so this is also a no-op change there).
    before_data: Mapped[dict | None] = mapped_column(JSON)
    after_data: Mapped[dict | None] = mapped_column(JSON)
    # String(45), not INET — see security.py's RefreshToken.ip_address for
    # the same MySQL-compatibility rationale.
    ip_address: Mapped[str | None] = mapped_column(String(45))
    user_agent: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.current_timestamp(), nullable=False, index=True
    )

    user = relationship("User")


class UserActivityLog(PKMixin, Base):
    """Auth/session security events (logins, lockouts) — distinct from
    AuditLog, which tracks clinical-data access/mutation, not session events."""

    __tablename__ = "user_activity_logs"
    __table_args__ = (Index("ix_user_activity_logs_user_id_created_at", "user_id", "created_at"),)

    user_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="SET NULL"))
    activity_type: Mapped[ActivityType] = mapped_column(SAEnum(ActivityType, name="activity_type"), nullable=False, index=True)
    ip_address: Mapped[str | None] = mapped_column(String(45))
    user_agent: Mapped[str | None] = mapped_column(String(500))
    device_info: Mapped[str | None] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.current_timestamp(), nullable=False)

    user = relationship("User")
