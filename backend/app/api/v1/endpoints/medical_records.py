"""Medical record endpoints (Module 12).

Route order: `/mine` and `/patient/{patient_uuid}` before `/{record_uuid}`.
"""

from __future__ import annotations

import uuid as uuid_pkg

from fastapi import APIRouter, Depends, status

from app.api.v1.deps import get_current_user, get_medical_record_service, require_doctor, require_patient
from app.models.enums import UserRole
from app.models.user import User
from app.schemas.common import PaginatedResponse
from app.schemas.medical_record import (
    DiagnosisCreateRequest,
    DiagnosisOut,
    MedicalRecordCreateRequest,
    MedicalRecordOut,
    MedicalRecordPatientView,
    MedicalRecordUpdateRequest,
)
from app.services.medical_record_service import MedicalRecordService
from app.utils.pagination import PaginationParams, pagination_params

router = APIRouter(prefix="/medical-records", tags=["medical-records"])


def _render(record, current_user: User) -> MedicalRecordOut | MedicalRecordPatientView:
    if current_user.role == UserRole.patient:
        return MedicalRecordPatientView.from_model(record)
    return MedicalRecordOut.from_model(record)


@router.post("", response_model=MedicalRecordOut, status_code=status.HTTP_201_CREATED, dependencies=[Depends(require_doctor)])
def create_record(
    payload: MedicalRecordCreateRequest,
    current_user: User = Depends(require_doctor),
    service: MedicalRecordService = Depends(get_medical_record_service),
) -> MedicalRecordOut:
    return MedicalRecordOut.from_model(service.create_record(payload, current_user=current_user))


@router.get("/mine", response_model=PaginatedResponse[MedicalRecordPatientView])
def list_my_records(
    pagination: PaginationParams = Depends(pagination_params),
    current_user: User = Depends(require_patient),
    service: MedicalRecordService = Depends(get_medical_record_service),
) -> PaginatedResponse[MedicalRecordPatientView]:
    records, total = service.list_my_records_as_patient(
        current_user=current_user, limit=pagination.limit, offset=pagination.offset
    )
    return PaginatedResponse[MedicalRecordPatientView](
        items=[MedicalRecordPatientView.from_model(r) for r in records],
        total=total,
        limit=pagination.limit,
        offset=pagination.offset,
    )


@router.get("/patient/{patient_uuid}", response_model=PaginatedResponse[MedicalRecordOut])
def list_patient_records(
    patient_uuid: uuid_pkg.UUID,
    pagination: PaginationParams = Depends(pagination_params),
    current_user: User = Depends(get_current_user),
    service: MedicalRecordService = Depends(get_medical_record_service),
) -> PaginatedResponse[MedicalRecordOut]:
    """A doctor's view of one patient's records (own patients only), or an admin's (any)."""
    records, total = service.list_patient_records_as_doctor(
        patient_uuid, current_user=current_user, limit=pagination.limit, offset=pagination.offset
    )
    return PaginatedResponse[MedicalRecordOut](
        items=[MedicalRecordOut.from_model(r) for r in records],
        total=total,
        limit=pagination.limit,
        offset=pagination.offset,
    )


@router.get("/{record_uuid}")
def get_record(
    record_uuid: uuid_pkg.UUID,
    current_user: User = Depends(get_current_user),
    service: MedicalRecordService = Depends(get_medical_record_service),
) -> MedicalRecordOut | MedicalRecordPatientView:
    return _render(service.get_record(record_uuid, current_user=current_user), current_user)


@router.patch("/{record_uuid}", response_model=MedicalRecordOut, dependencies=[Depends(require_doctor)])
def update_record(
    record_uuid: uuid_pkg.UUID,
    payload: MedicalRecordUpdateRequest,
    current_user: User = Depends(require_doctor),
    service: MedicalRecordService = Depends(get_medical_record_service),
) -> MedicalRecordOut:
    return MedicalRecordOut.from_model(service.update_record(record_uuid, payload, current_user=current_user))


@router.post(
    "/{record_uuid}/diagnoses",
    response_model=DiagnosisOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_doctor)],
)
def add_diagnosis(
    record_uuid: uuid_pkg.UUID,
    payload: DiagnosisCreateRequest,
    current_user: User = Depends(require_doctor),
    service: MedicalRecordService = Depends(get_medical_record_service),
) -> DiagnosisOut:
    return DiagnosisOut.from_model(service.add_diagnosis(record_uuid, payload, current_user=current_user))
