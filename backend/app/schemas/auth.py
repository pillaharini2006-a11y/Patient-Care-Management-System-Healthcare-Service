"""Authentication request/response DTOs (BACKEND_ARCHITECTURE.md §9).

Password fields share one structural validator
(`app.core.security.validate_password_policy`) so the length/complexity
rule is defined once and applied identically to registration,
password-change, password-reset-confirm, and (Module 8) admin-created
accounts.
"""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel, EmailStr, Field, field_validator

from app.core.security import validate_password_policy as _validate_password_policy
from app.models.enums import BloodGroupType, GenderType


class LoginRequest(BaseModel):
    """Credentials submitted to `/auth/login`."""

    username: str = Field(min_length=1, max_length=50)
    password: str = Field(min_length=1)
    remember_me: bool = False


class TokenResponse(BaseModel):
    """Issued token pair, returned by login and refresh."""

    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int = Field(description="Access token lifetime in seconds")


class RefreshRequest(BaseModel):
    """Body for `/auth/refresh` and `/auth/logout`."""

    refresh_token: str = Field(min_length=1)


class PatientRegisterRequest(BaseModel):
    """Self-service patient registration payload."""

    full_name: str = Field(min_length=1, max_length=150)
    username: str = Field(min_length=3, max_length=50, pattern=r"^[a-zA-Z0-9_.-]+$")
    email: EmailStr
    password: str
    date_of_birth: date
    gender: GenderType
    phone: str | None = Field(default=None, max_length=20)
    address: str | None = None
    blood_group: BloodGroupType = BloodGroupType.unknown

    @field_validator("password")
    @classmethod
    def _check_password(cls, value: str) -> str:
        return _validate_password_policy(value)

    @field_validator("date_of_birth")
    @classmethod
    def _check_date_of_birth(cls, value: date) -> date:
        """Reject a future date of birth at the API boundary too (also
        enforced at the database via `ck_patient_profiles_dob_past`)."""
        if value > date.today():
            raise ValueError("Date of birth cannot be in the future")
        return value


class ChangePasswordRequest(BaseModel):
    """Body for `/auth/change-password` (authenticated user)."""

    current_password: str = Field(min_length=1)
    new_password: str

    @field_validator("new_password")
    @classmethod
    def _check_new_password(cls, value: str) -> str:
        return _validate_password_policy(value)


class PasswordResetRequest(BaseModel):
    """Body for `/auth/password-reset/request`."""

    email: EmailStr


class PasswordResetConfirmRequest(BaseModel):
    """Body for `/auth/password-reset/confirm`."""

    token: str = Field(min_length=1)
    new_password: str

    @field_validator("new_password")
    @classmethod
    def _check_new_password(cls, value: str) -> str:
        return _validate_password_policy(value)


class MessageResponse(BaseModel):
    """Generic success message envelope for endpoints with no natural DTO."""

    message: str
