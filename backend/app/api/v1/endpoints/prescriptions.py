"""Prescription endpoints (Module 13). Route order: `/mine` and
`/patient/{patient_uuid}` before `/{prescription_uuid}`."""

from __future__ import annotations

import uuid as uuid_pkg

from fastapi import APIRouter, Depends, Response, status
from fastapi.responses import HTMLResponse

from app.api.v1.deps import get_current_user, get_prescription_service, require_doctor, require_patient
from app.models.user import User
from app.schemas.common import PaginatedResponse
from app.schemas.prescription import PrescriptionCreateRequest, PrescriptionOut, PrescriptionUpdateRequest
from app.services.prescription_service import PrescriptionService
from app.utils.pagination import PaginationParams, pagination_params

router = APIRouter(prefix="/prescriptions", tags=["prescriptions"])


@router.post("", response_model=PrescriptionOut, status_code=status.HTTP_201_CREATED, dependencies=[Depends(require_doctor)])
def create_prescription(
    payload: PrescriptionCreateRequest,
    current_user: User = Depends(require_doctor),
    service: PrescriptionService = Depends(get_prescription_service),
) -> PrescriptionOut:
    return PrescriptionOut.from_model(service.create_prescription(payload, current_user=current_user))


@router.get("/mine", response_model=PaginatedResponse[PrescriptionOut])
def list_my_prescriptions(
    pagination: PaginationParams = Depends(pagination_params),
    current_user: User = Depends(require_patient),
    service: PrescriptionService = Depends(get_prescription_service),
) -> PaginatedResponse[PrescriptionOut]:
    items, total = service.list_my_prescriptions(current_user=current_user, limit=pagination.limit, offset=pagination.offset)
    return PaginatedResponse[PrescriptionOut](
        items=[PrescriptionOut.from_model(p) for p in items], total=total, limit=pagination.limit, offset=pagination.offset
    )


@router.get("/patient/{patient_uuid}", response_model=PaginatedResponse[PrescriptionOut])
def list_patient_prescriptions(
    patient_uuid: uuid_pkg.UUID,
    pagination: PaginationParams = Depends(pagination_params),
    current_user: User = Depends(get_current_user),
    service: PrescriptionService = Depends(get_prescription_service),
) -> PaginatedResponse[PrescriptionOut]:
    items, total = service.list_patient_prescriptions_as_doctor(
        patient_uuid, current_user=current_user, limit=pagination.limit, offset=pagination.offset
    )
    return PaginatedResponse[PrescriptionOut](
        items=[PrescriptionOut.from_model(p) for p in items], total=total, limit=pagination.limit, offset=pagination.offset
    )


@router.get("/{prescription_uuid}", response_model=PrescriptionOut)
def get_prescription(
    prescription_uuid: uuid_pkg.UUID,
    current_user: User = Depends(get_current_user),
    service: PrescriptionService = Depends(get_prescription_service),
) -> PrescriptionOut:
    return PrescriptionOut.from_model(service.get_prescription(prescription_uuid, current_user=current_user))


@router.put("/{prescription_uuid}", response_model=PrescriptionOut, dependencies=[Depends(require_doctor)])
def update_prescription(
    prescription_uuid: uuid_pkg.UUID,
    payload: PrescriptionUpdateRequest,
    current_user: User = Depends(require_doctor),
    service: PrescriptionService = Depends(get_prescription_service),
) -> PrescriptionOut:
    return PrescriptionOut.from_model(
        service.update_prescription(prescription_uuid, payload, current_user=current_user)
    )


@router.delete("/{prescription_uuid}", status_code=status.HTTP_204_NO_CONTENT, response_class=Response, dependencies=[Depends(require_doctor)])
def delete_prescription(
    prescription_uuid: uuid_pkg.UUID,
    current_user: User = Depends(require_doctor),
    service: PrescriptionService = Depends(get_prescription_service),
) -> Response:
    service.delete_prescription(prescription_uuid, current_user=current_user)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{prescription_uuid}/download")
def download_prescription(
    prescription_uuid: uuid_pkg.UUID,
    current_user: User = Depends(get_current_user),
    service: PrescriptionService = Depends(get_prescription_service),
) -> Response:
    html_content = service.generate_prescription_html(prescription_uuid, current_user=current_user)
    return HTMLResponse(
        content=html_content,
        headers={"Content-Disposition": f'attachment; filename="prescription_{prescription_uuid}.html"'},
    )
