"""User-facing response DTOs (BACKEND_ARCHITECTURE.md §9).

`UserPublic` is the only shape of a `User` ever returned by the API — it
never includes `hashed_password` or the internal `id`, only the public
`uuid`.
"""

from __future__ import annotations

import uuid as uuid_pkg
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.core.security import validate_password_policy
from app.models.enums import UserRole
from app.models.user import User


class UserPublic(BaseModel):
    """Public, role-agnostic view of a user account."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid_pkg.UUID
    username: str
    full_name: str
    email: EmailStr
    role: UserRole
    is_active: bool
    last_login_at: datetime | None
    created_at: datetime

    @classmethod
    def from_model(cls, user: User) -> "UserPublic":
        """Build a `UserPublic` from a `User` ORM instance.

        Explicit mapping rather than `model_validate(user)` because the
        external `id` field is sourced from the ORM's `uuid` column, not
        its internal `id` — the two are deliberately different attribute
        names (ARCHITECTURE.md §5/§14: never expose the sequential
        internal id).

        Args:
            user: A loaded `User` ORM instance.

        Returns:
            The corresponding `UserPublic` DTO.
        """
        return cls(
            id=user.uuid,
            username=user.username,
            full_name=user.full_name,
            email=user.email,
            role=user.role,
            is_active=user.is_active,
            last_login_at=user.last_login_at,
            created_at=user.created_at,
        )


class AdminAccountCreateRequest(BaseModel):
    """Admin-only payload to create a new administrator account (Module 8).

    Only administrator accounts are created here. Doctor accounts require
    a `DoctorProfile` with its own mandatory fields (`specialization`,
    `license_number`) and belong to the Doctor module's onboarding flow,
    not this generic account-administration endpoint — see
    `docs/BACKEND_ARCHITECTURE.md` §7's `UserService`/`DoctorService`
    split.
    """

    full_name: str = Field(min_length=1, max_length=150)
    username: str = Field(min_length=3, max_length=50, pattern=r"^[a-zA-Z0-9_.-]+$")
    email: EmailStr
    password: str
    department: str | None = Field(default=None, max_length=100)
    phone: str | None = Field(default=None, max_length=20)

    @field_validator("password")
    @classmethod
    def _check_password(cls, value: str) -> str:
        return validate_password_policy(value)


class UserUpdateRequest(BaseModel):
    """Admin-only partial update to an account's basic fields (Module 8).

    Deliberately narrow: `username` and `role` are never editable through
    this endpoint (changing `role` without also migrating the profile
    table would violate the 1:1 `users` <-> `<role>_profiles` invariant —
    see `docs/DATABASE_DESIGN.md` §4). Activation state has its own
    dedicated `/admin/users/{id}/deactivate` and `/reactivate` endpoints
    rather than being a field here, so every status change is logged as
    its own distinct `user_activity_logs` event.
    """

    full_name: str | None = Field(default=None, min_length=1, max_length=150)
    email: EmailStr | None = None
