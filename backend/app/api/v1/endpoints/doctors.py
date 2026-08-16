"""Doctor directory + doctor-account endpoints (BACKEND_ARCHITECTURE.md §2/§8).

Per the permission matrix (BACKEND_ARCHITECTURE.md §5): directory reads are
open to any authenticated role; `/me` routes are doctor-only and inherently
self-scoped (no Layer 2 check needed — see `DoctorService`'s docstring);
account creation and admin-driven edits are admin-only.

Route order matters: `/me` is registered before `/{doctor_uuid}` so it
isn't swallowed by the UUID path parameter.
"""

from __future__ import annotations

import uuid as uuid_pkg

from fastapi import APIRouter, Depends, status

from app.api.v1.deps import get_current_user, get_doctor_service, require_admin, require_doctor
from app.models.enums import UserRole
from app.models.user import User
from app.schemas.common import PaginatedResponse
from app.schemas.doctor import (
    AdminDoctorCreateRequest,
    DoctorDirectoryEntry,
    DoctorProfileAdminUpdate,
    DoctorProfileDetail,
    DoctorProfileSelfUpdate,
)
from app.services.doctor_service import DoctorService
from app.utils.pagination import PaginationParams, pagination_params

router = APIRouter(prefix="/doctors", tags=["doctors"])


@router.get("")
def list_doctors(
    specialization: str | None = None,
    search: str | None = None,
    pagination: PaginationParams = Depends(pagination_params),
    current_user: User = Depends(get_current_user),
    service: DoctorService = Depends(get_doctor_service),
) -> PaginatedResponse[DoctorDirectoryEntry] | PaginatedResponse[DoctorProfileDetail]:
    """List doctors in the directory. Admins receive full profile details including email and license."""
    doctors, total = service.list_doctors(
        specialization=specialization, search=search, limit=pagination.limit, offset=pagination.offset
    )
    if current_user.role == UserRole.admin:
        return PaginatedResponse[DoctorProfileDetail](
            items=[DoctorProfileDetail.from_model(d) for d in doctors],
            total=total,
            limit=pagination.limit,
            offset=pagination.offset,
        )
    return PaginatedResponse[DoctorDirectoryEntry](
        items=[DoctorDirectoryEntry.from_model(d) for d in doctors],
        total=total,
        limit=pagination.limit,
        offset=pagination.offset,
    )



@router.get("/me", response_model=DoctorProfileDetail)
def get_my_profile(
    current_user: User = Depends(require_doctor), service: DoctorService = Depends(get_doctor_service)
) -> DoctorProfileDetail:
    """Fetch the caller's own doctor profile."""
    return DoctorProfileDetail.from_model(service.get_my_profile(current_user=current_user))


@router.patch("/me", response_model=DoctorProfileDetail)
def update_my_profile(
    payload: DoctorProfileSelfUpdate,
    current_user: User = Depends(require_doctor),
    service: DoctorService = Depends(get_doctor_service),
) -> DoctorProfileDetail:
    """Update the caller's own doctor profile fields."""
    return DoctorProfileDetail.from_model(service.update_my_profile(payload, current_user=current_user))


@router.get("/{doctor_uuid}")
def get_doctor(
    doctor_uuid: uuid_pkg.UUID,
    current_user: User = Depends(get_current_user),
    service: DoctorService = Depends(get_doctor_service),
) -> DoctorDirectoryEntry | DoctorProfileDetail:
    """Fetch one doctor's profile.

    Role-aware per the permission matrix (BACKEND_ARCHITECTURE.md §5:
    "doctors directory" is admin-full, everyone-else-public): an admin
    caller gets the full detail (credential/account fields included), any
    other authenticated role gets the public-safe directory entry. No
    `response_model=` here (deliberately) — a `Union` response_model risks
    FastAPI validating the output against the wrong member of the union
    when field sets overlap; returning the already-correct Pydantic
    instance directly is unambiguous and still fully documented via the
    `-> DoctorDirectoryEntry | DoctorProfileDetail` return annotation.
    """
    profile = service.get_doctor(doctor_uuid)
    if current_user.role == UserRole.admin:
        return DoctorProfileDetail.from_model(profile)
    return DoctorDirectoryEntry.from_model(profile)


@router.post(
    "", response_model=DoctorProfileDetail, status_code=status.HTTP_201_CREATED, dependencies=[Depends(require_admin)]
)
def create_doctor_account(
    payload: AdminDoctorCreateRequest, service: DoctorService = Depends(get_doctor_service)
) -> DoctorProfileDetail:
    """Onboard a new doctor account and profile (admin-only)."""
    return DoctorProfileDetail.from_model(service.create_doctor_account(payload))


@router.patch("/{doctor_uuid}", response_model=DoctorProfileDetail, dependencies=[Depends(require_admin)])
def update_doctor_profile(
    doctor_uuid: uuid_pkg.UUID,
    payload: DoctorProfileAdminUpdate,
    service: DoctorService = Depends(get_doctor_service),
) -> DoctorProfileDetail:
    """Update any doctor's profile, including `license_number` (admin-only)."""
    return DoctorProfileDetail.from_model(service.update_doctor_profile(doctor_uuid, payload))


from pydantic import BaseModel
from app.api.v1.deps import get_email_service
from app.services.email_service import EmailService


class SendDoctorCredentialsRequest(BaseModel):
    password: str


@router.post("/{doctor_uuid}/send-credentials", dependencies=[Depends(require_admin)])
def send_doctor_credentials(
    doctor_uuid: uuid_pkg.UUID,
    payload: SendDoctorCredentialsRequest,
    service: DoctorService = Depends(get_doctor_service),
    email_service: EmailService = Depends(get_email_service),
) -> dict[str, object]:
    """Send or resend login credentials email to a doctor (admin-only)."""
    profile = service.get_doctor(doctor_uuid)
    sent_ok, msg = email_service.send_doctor_credentials_email(
        to_email=profile.user.email,
        doctor_name=profile.user.full_name,
        username=profile.user.username,
        password=payload.password,
        specialization=profile.specialization,
    )
    return {"success": sent_ok, "message": msg, "doctor_email": profile.user.email}

