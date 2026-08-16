"""Patient profile + admin-lookup endpoints (BACKEND_ARCHITECTURE.md §2/§8).

Unlike `/doctors` (directory reads open to any authenticated role),
`/patients` list/detail routes are admin-only — patient profile data is
PHI-adjacent with no public-directory equivalent (see `schemas/patient.py`'s
module docstring). `/patients/me` is patient-only and inherently
self-scoped (no Layer 2 check needed — see `PatientService`'s docstring).

Route order matters: `/me` is registered before `/{patient_uuid}` so it
isn't swallowed by the UUID path parameter.
"""

from __future__ import annotations

import uuid as uuid_pkg

from fastapi import APIRouter, Depends

from app.api.v1.deps import get_patient_service, require_admin, require_patient
from app.models.user import User
from app.schemas.common import PaginatedResponse
from app.schemas.patient import PatientProfileAdminUpdate, PatientProfileDetail, PatientProfileSelfUpdate
from app.services.patient_service import PatientService
from app.utils.pagination import PaginationParams, pagination_params

router = APIRouter(prefix="/patients", tags=["patients"])


@router.get("", response_model=PaginatedResponse[PatientProfileDetail], dependencies=[Depends(require_admin)])
def list_patients(
    search: str | None = None,
    pagination: PaginationParams = Depends(pagination_params),
    service: PatientService = Depends(get_patient_service),
) -> PaginatedResponse[PatientProfileDetail]:
    """List patient profiles, optionally text-filtered (admin-only)."""
    patients, total = service.list_patients(search=search, limit=pagination.limit, offset=pagination.offset)
    return PaginatedResponse[PatientProfileDetail](
        items=[PatientProfileDetail.from_model(p) for p in patients],
        total=total,
        limit=pagination.limit,
        offset=pagination.offset,
    )


@router.get("/me", response_model=PatientProfileDetail)
def get_my_profile(
    current_user: User = Depends(require_patient), service: PatientService = Depends(get_patient_service)
) -> PatientProfileDetail:
    """Fetch the caller's own patient profile."""
    return PatientProfileDetail.from_model(service.get_my_profile(current_user=current_user))


@router.patch("/me", response_model=PatientProfileDetail)
def update_my_profile(
    payload: PatientProfileSelfUpdate,
    current_user: User = Depends(require_patient),
    service: PatientService = Depends(get_patient_service),
) -> PatientProfileDetail:
    """Update the caller's own patient profile fields."""
    return PatientProfileDetail.from_model(service.update_my_profile(payload, current_user=current_user))


@router.get("/{patient_uuid}", response_model=PatientProfileDetail, dependencies=[Depends(require_admin)])
def get_patient(
    patient_uuid: uuid_pkg.UUID, service: PatientService = Depends(get_patient_service)
) -> PatientProfileDetail:
    """Fetch one patient's full profile (admin-only)."""
    return PatientProfileDetail.from_model(service.get_patient(patient_uuid))


@router.patch("/{patient_uuid}", response_model=PatientProfileDetail, dependencies=[Depends(require_admin)])
def update_patient_profile(
    patient_uuid: uuid_pkg.UUID,
    payload: PatientProfileAdminUpdate,
    service: PatientService = Depends(get_patient_service),
) -> PatientProfileDetail:
    """Update any patient's profile, including `date_of_birth` (admin-only)."""
    return PatientProfileDetail.from_model(service.update_patient_profile(patient_uuid, payload))
