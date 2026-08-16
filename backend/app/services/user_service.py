"""User-management business logic — admin-driven account administration
(BACKEND_ARCHITECTURE.md §7).

Owns generic `users`-row administration only: listing/search, admin-created
administrator accounts, basic field updates, and activation/deactivation.
Role-specific onboarding that requires a profile with mandatory fields of
its own (`DoctorProfile.specialization`/`license_number`,
`PatientProfile.date_of_birth`) belongs to the Doctor/Patient modules, not
here — see `AdminAccountCreateRequest`'s docstring for the same boundary
stated on the schema side.
"""

from __future__ import annotations

import uuid as uuid_pkg

from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.core.logging import get_logger
from app.core.security import hash_password
from app.models.enums import ActivityType, UserRole
from app.models.profile import AdminProfile
from app.models.user import User
from app.repositories.refresh_token_repository import RefreshTokenRepository
from app.repositories.user_activity_log_repository import UserActivityLogRepository
from app.repositories.user_repository import UserRepository
from app.schemas.user import AdminAccountCreateRequest, UserUpdateRequest

logger = get_logger(__name__)


class UserService:
    """Admin-facing account-administration use cases.

    Authorization note: every method here is reached exclusively through
    `/admin/*` routes guarded by `require_admin` (Layer 1). Per the
    permission matrix (BACKEND_ARCHITECTURE.md §5), `users` administration
    is admin-full / doctor-none / patient-none — there is no partial,
    per-row access for this resource, so no Layer 2 `ensure_owner` check
    applies here (docs/AUTHORIZATION_GUIDE.md §1). The one exception,
    self-deactivation, is a business rule rather than an authorization
    check — see `deactivate_user`.
    """

    def __init__(
        self,
        *,
        user_repository: UserRepository,
        refresh_token_repository: RefreshTokenRepository,
        activity_log_repository: UserActivityLogRepository,
    ) -> None:
        """Wire the service to its repositories.

        Args:
            user_repository: Data access for `users`.
            refresh_token_repository: Data access for `refresh_tokens`,
                used to revoke sessions on deactivation.
            activity_log_repository: Data access for `user_activity_logs`.
        """
        self._users = user_repository
        self._refresh_tokens = refresh_token_repository
        self._activity_logs = activity_log_repository

    def list_users(
        self,
        *,
        role: UserRole | None,
        is_active: bool | None,
        search: str | None,
        limit: int,
        offset: int,
    ) -> tuple[list[User], int]:
        """List user accounts with optional filters, paginated.

        Args:
            role: Optional role filter.
            is_active: Optional active-status filter.
            search: Optional case-insensitive substring match against
                username, full name, or email.
            limit: Max rows to return.
            offset: Rows to skip.

        Returns:
            A tuple of (page of `User` rows, total matching row count).
        """
        return self._users.list_filtered(role=role, is_active=is_active, search=search, limit=limit, offset=offset)

    def get_user(self, user_uuid: uuid_pkg.UUID) -> User:
        """Fetch one user account by its public identifier.

        Args:
            user_uuid: The account's public UUID.

        Returns:
            The matching `User`.

        Raises:
            NotFoundError: If no account has that UUID.
        """
        user = self._users.get_by_uuid(user_uuid)
        if user is None:
            raise NotFoundError("User not found")
        return user

    def create_admin_account(self, payload: AdminAccountCreateRequest) -> User:
        """Create a new administrator account and its profile.

        Args:
            payload: Validated admin-account creation payload.

        Returns:
            The newly created `User` (role=admin).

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
                role=UserRole.admin,
                is_active=True,
            )
        )
        self._users.db.add(AdminProfile(user_id=user.id, department=payload.department, phone=payload.phone))
        self._users.db.commit()
        logger.info("admin_account_created", user_id=user.id, username=user.username)
        return user

    def update_user(self, user_uuid: uuid_pkg.UUID, payload: UserUpdateRequest) -> User:
        """Apply a partial update to an account's basic fields.

        Args:
            user_uuid: The account's public UUID.
            payload: Fields to update — unset fields are left unchanged.

        Returns:
            The updated `User`.

        Raises:
            NotFoundError: If no account has that UUID.
            ConflictError: If the new email is already registered to a
                different account.
        """
        user = self.get_user(user_uuid)
        updates = payload.model_dump(exclude_unset=True)

        new_email = updates.get("email")
        if new_email is not None and new_email != user.email and self._users.email_exists(new_email):
            raise ConflictError("Email already registered")

        for field, value in updates.items():
            setattr(user, field, value)

        if updates:
            self._activity_logs.record(user_id=user.id, activity_type=ActivityType.profile_update)
        self._users.db.commit()
        logger.info("user_updated", user_id=user.id, fields=list(updates.keys()))
        return user

    def deactivate_user(self, user_uuid: uuid_pkg.UUID, *, current_user: User) -> User:
        """Deactivate an account and revoke all of its active sessions.

        Args:
            user_uuid: The account's public UUID.
            current_user: The admin performing the action.

        Returns:
            The deactivated `User`.

        Raises:
            NotFoundError: If no account has that UUID.
            ValidationError: If the caller is targeting their own account —
                an admin locking themselves out is a business-rule
                violation, not an authorization failure, since admins are
                otherwise fully permitted to deactivate accounts.
        """
        user = self.get_user(user_uuid)
        if user.id == current_user.id:
            raise ValidationError("You cannot deactivate your own account")

        user.is_active = False
        self._refresh_tokens.revoke_all_for_user(user.id)
        self._activity_logs.record(user_id=user.id, activity_type=ActivityType.account_deactivated)
        self._users.db.commit()
        logger.info("user_deactivated", user_id=user.id, deactivated_by=current_user.id)
        return user

    def reactivate_user(self, user_uuid: uuid_pkg.UUID, *, current_user: User) -> User:
        """Reactivate a previously deactivated account.

        Args:
            user_uuid: The account's public UUID.
            current_user: The admin performing the action.

        Returns:
            The reactivated `User`.

        Raises:
            NotFoundError: If no account has that UUID.
        """
        user = self.get_user(user_uuid)
        user.is_active = True
        self._activity_logs.record(user_id=user.id, activity_type=ActivityType.account_reactivated)
        self._users.db.commit()
        logger.info("user_reactivated", user_id=user.id, reactivated_by=current_user.id)
        return user
