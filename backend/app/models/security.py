"""Authentication session tables — `refresh_tokens` and `password_reset_tokens`.

Architectural extension beyond the original 20-table design in
docs/DATABASE_DESIGN.md: ARCHITECTURE.md §5 originally specified Redis for
refresh-token revocation, but this build's tech stack has no Redis (see
BACKEND_ARCHITECTURE.md's config section for the documented deviation).
MySQL is the only durable store here, so revocable session state is
modeled as ordinary tables instead — see docs/DATABASE_DESIGN.md §13 for
the full rationale, columns, and index design this file implements.
"""

from datetime import datetime

from sqlalchemy import BigInteger, Boolean, DateTime, ForeignKey, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.mixins import PKMixin


class RefreshToken(PKMixin, Base):
    """One row per issued refresh token; rotated (never updated in place) on use.

    Only `token_hash` (SHA-256 of the opaque token) is stored — the raw
    token is never persisted, mirroring how `users.hashed_password` is
    never the plaintext password.
    """

    __tablename__ = "refresh_tokens"

    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    token_hash: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.current_timestamp(), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    replaced_by_token_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("refresh_tokens.id", ondelete="SET NULL")
    )
    remember_me: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # String(45), not a native INET type — MySQL has no IP-address column
    # type (PostgreSQL's INET was used pre-migration); 45 chars is the
    # documented max length of a formatted IPv6 address literal.
    ip_address: Mapped[str | None] = mapped_column(String(45))
    user_agent: Mapped[str | None] = mapped_column(String(500))

    user = relationship("User", foreign_keys=[user_id])

    @property
    def is_active(self) -> bool:
        """True if this token has neither expired nor been revoked."""
        return self.revoked_at is None and self.expires_at > datetime.now(self.expires_at.tzinfo)


class PasswordResetToken(PKMixin, Base):
    """One row per issued password-reset token; single-use via `used_at`."""

    __tablename__ = "password_reset_tokens"

    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    token_hash: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.current_timestamp(), nullable=False)

    user = relationship("User", foreign_keys=[user_id])

    @property
    def is_valid(self) -> bool:
        """True if this reset token is unused and unexpired."""
        return self.used_at is None and self.expires_at > datetime.now(self.expires_at.tzinfo)
