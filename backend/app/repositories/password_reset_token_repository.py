"""Data access for `PasswordResetToken` (DATABASE_DESIGN.md §13)."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select

from app.models.security import PasswordResetToken
from app.repositories.base import BaseRepository


class PasswordResetTokenRepository(BaseRepository[PasswordResetToken]):
    """Repository for the `password_reset_tokens` table."""

    model = PasswordResetToken

    def get_by_token_hash(self, token_hash: str) -> PasswordResetToken | None:
        """Fetch a password-reset token row by its SHA-256 hash.

        Args:
            token_hash: `hash_token(raw_token)` of the client-presented token.

        Returns:
            The matching `PasswordResetToken`, or None if no row matches.
        """
        stmt = select(PasswordResetToken).where(PasswordResetToken.token_hash == token_hash)
        return self.db.execute(stmt).scalar_one_or_none()

    def mark_used(self, token: PasswordResetToken) -> PasswordResetToken:
        """Mark a reset token as consumed, enforcing single use.

        Args:
            token: A previously loaded `PasswordResetToken` instance.

        Returns:
            The same instance, now marked used.
        """
        token.used_at = datetime.now(timezone.utc)
        self.db.flush()
        return token
