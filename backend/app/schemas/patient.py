"""Patient-facing DTOs (BACKEND_ARCHITECTURE.md §9).

Unlike `DoctorProfile` (which has a public directory any authenticated
role may browse), `PatientProfile` has no public-facing view at all —
every route that returns one is either the patient's own `/patients/me`
or an admin's `/patients/{id}` (BACKEND_ARCHITECTURE.md §5: patient
profile data is PHI-adjacent, admin-lookup-only, never a directory a
doctor or another patient can browse). So there is only one response
shape here, `PatientProfileDetail`, rather than the
directory-entry/detail split `schemas/doctor.py` uses.
"""

from __future__ import annotations

import uuid as uuid_pkg
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.models.enums import BloodGroupType, GenderType
from app.models.profile import PatientProfile


class PatientProfileDetail(BaseModel):
    """Full patient profile — the patient's own view, or an admin's view of any patient."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid_pkg.UUID
    username: str
    full_name: str
    email: EmailStr
    is_active: bool
    date_of_birth: date
    gender: GenderType
    phone: str | None
    address: str | None
    blood_group: BloodGroupType
    emergency_contact_name: str | None
    emergency_contact_phone: str | None
    created_at: datetime

    @classmethod
    def from_model(cls, profile: PatientProfile) -> "PatientProfileDetail":
        """Build a `PatientProfileDetail` from a loaded `PatientProfile` (with `.user` populated).

        Args:
            profile: A `PatientProfile` ORM instance whose `.user`
                relationship is already loaded (eager-loaded by the repository).

        Returns:
            The corresponding full-detail DTO.
        """
        return cls(
            id=profile.uuid,
            username=profile.user.username,
            full_name=profile.user.full_name,
            email=profile.user.email,
            is_active=profile.user.is_active,
            date_of_birth=profile.date_of_birth,
            gender=profile.gender,
            phone=profile.phone,
            address=profile.address,
            blood_group=profile.blood_group,
            emergency_contact_name=profile.emergency_contact_name,
            emergency_contact_phone=profile.emergency_contact_phone,
            created_at=profile.created_at,
        )


class PatientProfileSelfUpdate(BaseModel):
    """Partial self-service update to a patient's own profile.

    `date_of_birth` is deliberately excluded — an identity-verification
    field corrected by an admin only, via `PatientProfileAdminUpdate`,
    mirroring how `DoctorProfileSelfUpdate` excludes `license_number`.
    """

    gender: GenderType | None = None
    phone: str | None = Field(default=None, max_length=20)
    address: str | None = None
    blood_group: BloodGroupType | None = None
    emergency_contact_name: str | None = Field(default=None, max_length=150)
    emergency_contact_phone: str | None = Field(default=None, max_length=20)


class PatientProfileAdminUpdate(PatientProfileSelfUpdate):
    """Admin-only partial update — extends the self-update fields with `date_of_birth`."""

    date_of_birth: date | None = None

    @field_validator("date_of_birth")
    @classmethod
    def _check_date_of_birth(cls, value: date | None) -> date | None:
        """Reject a future date of birth — the only enforcement of this rule now that
        MySQL rejects a `CHECK (date_of_birth <= CURRENT_DATE)` constraint outright
        (non-deterministic function; see `app/models/profile.py`'s `PatientProfile`)."""
        if value is not None and value > date.today():
            raise ValueError("Date of birth cannot be in the future")
        return value
