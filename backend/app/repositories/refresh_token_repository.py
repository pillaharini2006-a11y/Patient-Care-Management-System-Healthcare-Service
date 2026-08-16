"""Data access for `RefreshToken` (session/revocation store — DATABASE_DESIGN.md §13)."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select, update

from app.models.security import RefreshToken
from app.repositories.base import BaseRepository


class RefreshTokenRepository(BaseRepository[RefreshToken]):
    """Repository for the `refresh_tokens` table."""

    model = RefreshToken

    def get_by_token_hash(self, token_hash: str) -> RefreshToken | None:
        """Fetch a refresh token row by its SHA-256 hash.

        Args:
            token_hash: `hash_token(raw_token)` of the client-presented token.

        Returns:
            The matching `RefreshToken`, or None if no row matches.
        """
        stmt = select(RefreshToken).where(RefreshToken.token_hash == token_hash)
        return self.db.execute(stmt).scalar_one_or_none()

    def revoke(self, token: RefreshToken, *, replaced_by_token_id: int | None = None) -> RefreshToken:
        """Mark one refresh token revoked (used for logout and rotation).

        Args:
            token: A previously loaded `RefreshToken` instance.
            replaced_by_token_id: The id of the token that superseded this
                one, if revoked as part of rotation; None for a plain logout.

        Returns:
            The same instance, now revoked.
        """
        token.revoked_at = datetime.now(timezone.utc)
        token.replaced_by_token_id = replaced_by_token_id
        self.db.flush()
        return token

    def revoke_all_for_user(self, user_id: int) -> int:
        """Revoke every currently-active refresh token for a user.

        Used for "log out everywhere" and forced-invalidation after a
        password change/reset.

        Args:
            user_id: Internal `users.id` whose sessions should be revoked.

        Returns:
            The number of tokens revoked.
        """
        now = datetime.now(timezone.utc)
        stmt = (
            update(RefreshToken)
            .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=now)
        )
        result = self.db.execute(stmt)
        self.db.flush()
        return result.rowcount or 0
