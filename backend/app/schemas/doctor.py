"""Doctor-facing DTOs (BACKEND_ARCHITECTURE.md §9).

Two response shapes, matching the permission matrix (BACKEND_ARCHITECTURE.md
§5: "doctors directory" is admin-full / doctor-read-own-write-own /
patient-read-public):

- `DoctorDirectoryEntry` — the public-safe view any authenticated role may
  see (directory browsing). Never includes `license_number`, `email`, or
  account-status fields.
- `DoctorProfileDetail` — the full view, returned only from the doctor's
  own `/doctors/me` or an admin's `/doctors/{id}` — adds credential and
  account fields.
"""

from __future__ import annotations

import uuid as uuid_pkg
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.core.security import validate_password_policy
from app.models.profile import DoctorProfile


class DoctorDirectoryEntry(BaseModel):
    """Public-safe directory listing — visible to any authenticated role."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid_pkg.UUID
    full_name: str
    specialization: str
    years_of_experience: int | None
    consultation_fee: float | None
    qualification: str | None
    bio: str | None

    @classmethod
    def from_model(cls, profile: DoctorProfile) -> "DoctorDirectoryEntry":
        """Build a `DoctorDirectoryEntry` from a loaded `DoctorProfile` (with `.user` populated).

        Args:
            profile: A `DoctorProfile` ORM instance whose `.user` relationship
                is already loaded (eager-loaded by the repository).

        Returns:
            The corresponding public-safe DTO.
        """
        return cls(
            id=profile.uuid,
            full_name=profile.user.full_name,
            specialization=profile.specialization,
            years_of_experience=profile.years_of_experience,
            consultation_fee=float(profile.consultation_fee) if profile.consultation_fee is not None else None,
            qualification=profile.qualification,
            bio=profile.bio,
        )


class DoctorProfileDetail(BaseModel):
    """Full profile — the doctor's own view, or an admin's view of any doctor."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid_pkg.UUID
    username: str
    full_name: str
    email: EmailStr
    is_active: bool
    specialization: str
    license_number: str
    years_of_experience: int | None
    consultation_fee: float | None
    phone: str | None
    qualification: str | None
    bio: str | None
    created_at: datetime

    @classmethod
    def from_model(cls, profile: DoctorProfile) -> "DoctorProfileDetail":
        """Build a `DoctorProfileDetail` from a loaded `DoctorProfile` (with `.user` populated).

        Args:
            profile: A `DoctorProfile` ORM instance whose `.user` relationship
                is already loaded.

        Returns:
            The corresponding full-detail DTO.
        """
        return cls(
            id=profile.uuid,
            username=profile.user.username,
            full_name=profile.user.full_name,
            email=profile.user.email,
            is_active=profile.user.is_active,
            specialization=profile.specialization,
            license_number=profile.license_number,
            years_of_experience=profile.years_of_experience,
            consultation_fee=float(profile.consultation_fee) if profile.consultation_fee is not None else None,
            phone=profile.phone,
            qualification=profile.qualification,
            bio=profile.bio,
            created_at=profile.created_at,
        )


class AdminDoctorCreateRequest(BaseModel):
    """Admin-only payload to onboard a new doctor account + profile.

    Doctor accounts are created here rather than in Module 8's generic
    `UserService` because a doctor requires a `DoctorProfile` with its own
    mandatory fields (`specialization`, `license_number`) — see
    `docs/BACKEND_ARCHITECTURE.md` §7's `UserService`/`DoctorService` split,
    established in Module 8's `AdminAccountCreateRequest` docstring.
    """

    full_name: str = Field(min_length=1, max_length=150)
    username: str = Field(min_length=3, max_length=50, pattern=r"^[a-zA-Z0-9_.-]+$")
    email: EmailStr
    password: str
    specialization: str = Field(min_length=1, max_length=100)
    license_number: str = Field(min_length=1, max_length=50)
    years_of_experience: int | None = Field(default=None, ge=0)
    consultation_fee: float | None = Field(default=None, ge=0)
    phone: str | None = Field(default=None, max_length=20)
    qualification: str | None = Field(default=None, max_length=255)
    bio: str | None = None

    @field_validator("password")
    @classmethod
    def _check_password(cls, value: str) -> str:
        return validate_password_policy(value)


class DoctorProfileSelfUpdate(BaseModel):
    """Partial self-service update to a doctor's own profile.

    `license_number` is deliberately excluded — a professional credential
    identifier is admin-corrected only, via `DoctorProfileAdminUpdate`.
    """

    specialization: str | None = Field(default=None, min_length=1, max_length=100)
    years_of_experience: int | None = Field(default=None, ge=0)
    consultation_fee: float | None = Field(default=None, ge=0)
    phone: str | None = Field(default=None, max_length=20)
    qualification: str | None = Field(default=None, max_length=255)
    bio: str | None = None


class DoctorProfileAdminUpdate(DoctorProfileSelfUpdate):
    """Admin-only partial update — extends the self-update fields with `license_number`."""

    license_number: str | None = Field(default=None, min_length=1, max_length=50)
