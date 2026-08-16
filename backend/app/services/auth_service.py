"""Authentication business logic (ARCHITECTURE.md §5, BACKEND_ARCHITECTURE.md §7).

Orchestrates the user, refresh-token, password-reset-token, and
activity-log repositories; owns every authentication business rule
(credential verification, token rotation, revocation, password policy
enforcement at the domain level). Routers call exactly one method here per
endpoint and never touch a repository or `core.security` directly.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.core.config import Settings
from app.core.exceptions import AuthenticationError, ConflictError, NotFoundError
from app.core.logging import get_logger
from app.core.security import (
    create_access_token,
    generate_opaque_token,
    hash_password,
    hash_token,
    verify_password,
)
from app.models.enums import ActivityType, UserRole
from app.models.profile import PatientProfile
from app.models.security import PasswordResetToken, RefreshToken
from app.models.user import User
from app.repositories.password_reset_token_repository import PasswordResetTokenRepository
from app.repositories.refresh_token_repository import RefreshTokenRepository
from app.repositories.user_activity_log_repository import UserActivityLogRepository
from app.repositories.user_repository import UserRepository
from app.schemas.auth import PatientRegisterRequest, TokenResponse

logger = get_logger(__name__)

_PASSWORD_RESET_MESSAGE = "If an account with that email exists, a password reset link has been sent."


class AuthService:
    """Authentication, session, and password-lifecycle use cases."""

    def __init__(
        self,
        *,
        user_repository: UserRepository,
        refresh_token_repository: RefreshTokenRepository,
        password_reset_token_repository: PasswordResetTokenRepository,
        activity_log_repository: UserActivityLogRepository,
        settings: Settings,
    ) -> None:
        """Wire the service to its repositories and configuration.

        Args:
            user_repository: Data access for `users`.
            refresh_token_repository: Data access for `refresh_tokens`.
            password_reset_token_repository: Data access for `password_reset_tokens`.
            activity_log_repository: Data access for `user_activity_logs`.
            settings: Application configuration (token lifetimes, policy).
        """
        self._users = user_repository
        self._refresh_tokens = refresh_token_repository
        self._password_reset_tokens = password_reset_token_repository
        self._activity_logs = activity_log_repository
        self._settings = settings

    def register_patient(self, payload: PatientRegisterRequest) -> User:
        """Create a new patient account and profile.

        Args:
            payload: Validated registration payload.

        Returns:
            The newly created `User`.

        Raises:
            ConflictError: If the username or email is already registered.
        """
        if self._users.username_exists(payload.username):
            raise ConflictError("Username already exists")
        if self._users.email_exists(payload.email):
            raise ConflictError("Email already registered")

        user = self._users.create(
            User(
                full_name=payload.full_name,
                username=payload.username,
                email=payload.email,
                hashed_password=hash_password(payload.password),
                role=UserRole.patient,
                is_active=True,
            )
        )
        self._users.db.add(
            PatientProfile(
                user_id=user.id,
                date_of_birth=payload.date_of_birth,
                gender=payload.gender,
                phone=payload.phone,
                address=payload.address,
                blood_group=payload.blood_group,
            )
        )
        self._users.db.commit()
        logger.info("patient_registered", user_id=user.id, username=user.username)
        return user

    def login(
        self,
        *,
        username: str,
        password: str,
        remember_me: bool,
        ip_address: str | None,
        user_agent: str | None,
    ) -> TokenResponse:
        """Authenticate a user and issue an access/refresh token pair.

        Args:
            username: Submitted username.
            password: Submitted plaintext password.
            remember_me: Whether to issue a long-lived refresh token.
            ip_address: Caller's IP, for the activity log.
            user_agent: Caller's User-Agent header, for the activity log.

        Returns:
            A fresh `TokenResponse`.

        Raises:
            AuthenticationError: If credentials are invalid or the account
                is inactive. The message is deliberately generic — it never
                reveals whether the username exists.
        """
        user = self._users.get_by_username(username)
        if user is None or not verify_password(password, user.hashed_password):
            self._activity_logs.record(
                user_id=user.id if user else None,
                activity_type=ActivityType.login_failed,
                ip_address=ip_address,
                user_agent=user_agent,
            )
            self._users.db.commit()
            raise AuthenticationError("Incorrect username or password")

        if not user.is_active:
            self._activity_logs.record(
                user_id=user.id,
                activity_type=ActivityType.login_failed,
                ip_address=ip_address,
                user_agent=user_agent,
            )
            self._users.db.commit()
            raise AuthenticationError("This account has been deactivated")

        token_response, _ = self._issue_token_pair(
            user, remember_me=remember_me, ip_address=ip_address, user_agent=user_agent
        )
        self._users.update_last_login(user)
        self._activity_logs.record(
            user_id=user.id,
            activity_type=ActivityType.login_success,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        self._users.db.commit()
        logger.info("login_succeeded", user_id=user.id, role=user.role.value)
        return token_response

    def refresh(
        self, *, raw_refresh_token: str, ip_address: str | None, user_agent: str | None
    ) -> TokenResponse:
        """Rotate a refresh token: revoke the old one, issue a new pair.

        Args:
            raw_refresh_token: The refresh token presented by the client.
            ip_address: Caller's IP, recorded on the newly issued token.
            user_agent: Caller's User-Agent, recorded on the newly issued token.

        Returns:
            A fresh `TokenResponse`.

        Raises:
            AuthenticationError: If the token is unknown, expired, already
                revoked, or its owning account is inactive.
        """
        stored = self._refresh_tokens.get_by_token_hash(hash_token(raw_refresh_token))
        if stored is None or not stored.is_active:
            raise AuthenticationError("Invalid or expired refresh token")

        user = self._users.get_by_id(stored.user_id)
        if user is None or not user.is_active:
            raise AuthenticationError("Invalid or expired refresh token")

        token_response, new_stored = self._issue_token_pair(
            user, remember_me=stored.remember_me, ip_address=ip_address, user_agent=user_agent
        )
        self._refresh_tokens.revoke(stored, replaced_by_token_id=new_stored.id)
        self._users.db.commit()
        logger.info("refresh_token_rotated", user_id=user.id, old_token_id=stored.id, new_token_id=new_stored.id)
        return token_response

    def logout(self, *, current_user: User, raw_refresh_token: str) -> None:
        """Revoke one refresh token, ending that session.

        Args:
            current_user: The authenticated caller (from the access token).
            raw_refresh_token: The specific session's refresh token to revoke.
        """
        stored = self._refresh_tokens.get_by_token_hash(hash_token(raw_refresh_token))
        if stored is not None and stored.user_id == current_user.id:
            self._refresh_tokens.revoke(stored)
        self._activity_logs.record(user_id=current_user.id, activity_type=ActivityType.logout)
        self._users.db.commit()
        logger.info("logout_succeeded", user_id=current_user.id)

    def logout_all(self, *, current_user: User) -> int:
        """Revoke every active refresh token for the current user.

        Args:
            current_user: The authenticated caller.

        Returns:
            The number of sessions revoked.
        """
        revoked_count = self._refresh_tokens.revoke_all_for_user(current_user.id)
        self._activity_logs.record(user_id=current_user.id, activity_type=ActivityType.logout)
        self._users.db.commit()
        logger.info("logout_all_succeeded", user_id=current_user.id, revoked_count=revoked_count)
        return revoked_count

    def change_password(self, *, current_user: User, current_password: str, new_password: str) -> None:
        """Change the password for an authenticated user.

        Revokes every other active session, so a stolen still-valid access
        token cannot outlive the password change it should have invalidated.

        Args:
            current_user: The authenticated caller.
            current_password: The caller's current plaintext password, for
                re-verification before allowing the change.
            new_password: The new plaintext password (already policy-validated
                by `ChangePasswordRequest`).

        Raises:
            AuthenticationError: If `current_password` does not match.
        """
        if not verify_password(current_password, current_user.hashed_password):
            raise AuthenticationError("Current password is incorrect")

        current_user.hashed_password = hash_password(new_password)
        self._refresh_tokens.revoke_all_for_user(current_user.id)
        self._activity_logs.record(user_id=current_user.id, activity_type=ActivityType.password_change)
        self._users.db.commit()
        logger.info("password_changed", user_id=current_user.id)

    def request_password_reset(self, *, email: str) -> None:
        """Issue a password-reset token if the email is registered.

        Always behaves identically to the caller regardless of whether the
        email exists, to avoid leaking account existence
        (`_PASSWORD_RESET_MESSAGE` is what the router returns either way).

        Args:
            email: The email address submitted for reset.
        """
        user = self._users.get_by_email(email)
        if user is None:
            logger.info("password_reset_requested_unknown_email")
            return

        raw_token = generate_opaque_token()
        expires_at = datetime.now(timezone.utc) + timedelta(minutes=self._settings.PASSWORD_RESET_TOKEN_EXPIRE_MINUTES)
        self._password_reset_tokens.create(
            PasswordResetToken(user_id=user.id, token_hash=hash_token(raw_token), expires_at=expires_at)
        )
        self._activity_logs.record(user_id=user.id, activity_type=ActivityType.password_reset_request)
        self._users.db.commit()
        logger.info("password_reset_requested", user_id=user.id)

        if self._settings.ENVIRONMENT.value == "local":
            # No email/SMTP service is part of this build's tech stack
            # (local filesystem + Python + PostgreSQL only). Logging the raw
            # token in local development only is the documented stand-in for
            # "deliver it out of band" — never logged outside `local`.
            logger.info("password_reset_token_issued_dev_only", user_id=user.id, raw_token=raw_token)

    def confirm_password_reset(self, *, raw_token: str, new_password: str) -> None:
        """Consume a password-reset token and set a new password.

        Args:
            raw_token: The token the user received (or read from dev logs).
            new_password: The new plaintext password (already policy-validated).

        Raises:
            AuthenticationError: If the token is unknown, expired, or already used.
            NotFoundError: If the token's owning user no longer exists.
        """
        stored = self._password_reset_tokens.get_by_token_hash(hash_token(raw_token))
        if stored is None or not stored.is_valid:
            raise AuthenticationError("Invalid or expired password reset token")

        user = self._users.get_by_id(stored.user_id)
        if user is None:
            raise NotFoundError("Account associated with this token no longer exists")

        user.hashed_password = hash_password(new_password)
        self._password_reset_tokens.mark_used(stored)
        self._refresh_tokens.revoke_all_for_user(user.id)
        self._activity_logs.record(user_id=user.id, activity_type=ActivityType.password_change)
        self._users.db.commit()
        logger.info("password_reset_confirmed", user_id=user.id)

    def _issue_token_pair(
        self, user: User, *, remember_me: bool, ip_address: str | None, user_agent: str | None
    ) -> tuple[TokenResponse, RefreshToken]:
        """Create and persist a new access/refresh token pair for `user`.

        Args:
            user: The user to issue tokens for.
            remember_me: Selects the refresh token's expiry window.
            ip_address: Recorded on the new `RefreshToken` row.
            user_agent: Recorded on the new `RefreshToken` row.

        Returns:
            A tuple of the new `TokenResponse` (including the raw, unhashed
            refresh token — the only time it ever exists outside the
            client) and the persisted `RefreshToken` row, so callers that
            need its internal id (e.g. rotation bookkeeping) don't have to
            re-query it by hash.
        """
        access_token = create_access_token(user_id=user.id, role=user.role.value, settings=self._settings)

        raw_refresh_token = generate_opaque_token()
        expire_days = (
            self._settings.REMEMBER_ME_REFRESH_TOKEN_EXPIRE_DAYS
            if remember_me
            else self._settings.REFRESH_TOKEN_EXPIRE_DAYS
        )
        expires_at = datetime.now(timezone.utc) + timedelta(days=expire_days)
        new_token = self._refresh_tokens.create(
            RefreshToken(
                user_id=user.id,
                token_hash=hash_token(raw_refresh_token),
                expires_at=expires_at,
                remember_me=remember_me,
                ip_address=ip_address,
                user_agent=user_agent,
            )
        )

        token_response = TokenResponse(
            access_token=access_token,
            refresh_token=raw_refresh_token,
            expires_in=self._settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        )
        return token_response, new_token
