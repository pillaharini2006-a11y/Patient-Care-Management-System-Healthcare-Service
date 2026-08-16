"""Medical report + surgery history endpoints (Module 15).

Doctor can create, read, and update reports/surgeries for treated patients.
Patient has read-only access to own reports/surgeries.
Admin has no access to medical reports.
"""

from __future__ import annotations

import uuid as uuid_pkg

from fastapi import APIRouter, Depends, Response, status

from app.api.v1.deps import get_report_service, require_doctor, require_patient
from app.models.user import User
from app.schemas.common import PaginatedResponse
from app.schemas.report import (
    MedicalReportCreateRequest,
    MedicalReportOut,
    MedicalReportUpdateRequest,
    SurgeryHistoryCreateRequest,
    SurgeryHistoryOut,
    SurgeryHistoryUpdateRequest,
)
from app.services.report_service import ReportService
from app.utils.pagination import PaginationParams, pagination_params

router = APIRouter(prefix="/medical-reports", tags=["reports"])
surgery_router = APIRouter(prefix="/surgery-history", tags=["reports"])


@router.post("", response_model=MedicalReportOut, status_code=status.HTTP_201_CREATED, dependencies=[Depends(require_doctor)])
def create_report(
    payload: MedicalReportCreateRequest,
    current_user: User = Depends(require_doctor),
    service: ReportService = Depends(get_report_service),
) -> MedicalReportOut:
    return MedicalReportOut.from_model(service.create_report(payload, current_user=current_user))


@router.put("/{report_uuid}", response_model=MedicalReportOut, dependencies=[Depends(require_doctor)])
def update_report(
    report_uuid: uuid_pkg.UUID,
    payload: MedicalReportUpdateRequest,
    current_user: User = Depends(require_doctor),
    service: ReportService = Depends(get_report_service),
) -> MedicalReportOut:
    return MedicalReportOut.from_model(service.update_report(report_uuid, payload, current_user=current_user))


@router.get("/mine", response_model=PaginatedResponse[MedicalReportOut])
def list_my_reports(
    pagination: PaginationParams = Depends(pagination_params),
    current_user: User = Depends(require_patient),
    service: ReportService = Depends(get_report_service),
) -> PaginatedResponse[MedicalReportOut]:
    items, total = service.list_my_reports(current_user=current_user, limit=pagination.limit, offset=pagination.offset)
    return PaginatedResponse[MedicalReportOut](
        items=[MedicalReportOut.from_model(r) for r in items], total=total, limit=pagination.limit, offset=pagination.offset
    )


@router.get("/patient/{patient_uuid}", response_model=PaginatedResponse[MedicalReportOut], dependencies=[Depends(require_doctor)])
def list_patient_reports(
    patient_uuid: uuid_pkg.UUID,
    pagination: PaginationParams = Depends(pagination_params),
    current_user: User = Depends(require_doctor),
    service: ReportService = Depends(get_report_service),
) -> PaginatedResponse[MedicalReportOut]:
    items, total = service.list_patient_reports(
        patient_uuid, current_user=current_user, limit=pagination.limit, offset=pagination.offset
    )
    return PaginatedResponse[MedicalReportOut](
        items=[MedicalReportOut.from_model(r) for r in items], total=total, limit=pagination.limit, offset=pagination.offset
    )


@surgery_router.post("", response_model=SurgeryHistoryOut, status_code=status.HTTP_201_CREATED, dependencies=[Depends(require_doctor)])
def create_surgery_record(
    payload: SurgeryHistoryCreateRequest,
    current_user: User = Depends(require_doctor),
    service: ReportService = Depends(get_report_service),
) -> SurgeryHistoryOut:
    return SurgeryHistoryOut.from_model(service.create_surgery_record(payload, current_user=current_user))


@surgery_router.put("/{surgery_uuid}", response_model=SurgeryHistoryOut, dependencies=[Depends(require_doctor)])
def update_surgery_record(
    surgery_uuid: uuid_pkg.UUID,
    payload: SurgeryHistoryUpdateRequest,
    current_user: User = Depends(require_doctor),
    service: ReportService = Depends(get_report_service),
) -> SurgeryHistoryOut:
    return SurgeryHistoryOut.from_model(service.update_surgery_record(surgery_uuid, payload, current_user=current_user))


@surgery_router.get("/mine", response_model=PaginatedResponse[SurgeryHistoryOut])
def list_my_surgeries(
    pagination: PaginationParams = Depends(pagination_params),
    current_user: User = Depends(require_patient),
    service: ReportService = Depends(get_report_service),
) -> PaginatedResponse[SurgeryHistoryOut]:
    items, total = service.list_my_surgeries(current_user=current_user, limit=pagination.limit, offset=pagination.offset)
    return PaginatedResponse[SurgeryHistoryOut](
        items=[SurgeryHistoryOut.from_model(s) for s in items], total=total, limit=pagination.limit, offset=pagination.offset
    )


@router.delete("/{report_uuid}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[Depends(require_doctor)])
def delete_report(
    report_uuid: uuid_pkg.UUID,
    current_user: User = Depends(require_doctor),
    service: ReportService = Depends(get_report_service),
) -> Response:
    service.delete_report(report_uuid, current_user=current_user)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@surgery_router.get("/patient/{patient_uuid}", response_model=PaginatedResponse[SurgeryHistoryOut], dependencies=[Depends(require_doctor)])
def list_patient_surgeries(
    patient_uuid: uuid_pkg.UUID,
    pagination: PaginationParams = Depends(pagination_params),
    current_user: User = Depends(require_doctor),
    service: ReportService = Depends(get_report_service),
) -> PaginatedResponse[SurgeryHistoryOut]:
    items, total = service.list_patient_surgeries(
        patient_uuid, current_user=current_user, limit=pagination.limit, offset=pagination.offset
    )
    return PaginatedResponse[SurgeryHistoryOut](
        items=[SurgeryHistoryOut.from_model(s) for s in items], total=total, limit=pagination.limit, offset=pagination.offset
    )


@surgery_router.delete("/{surgery_uuid}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[Depends(require_doctor)])
def delete_surgery_record(
    surgery_uuid: uuid_pkg.UUID,
    current_user: User = Depends(require_doctor),
    service: ReportService = Depends(get_report_service),
) -> Response:
    service.delete_surgery_record(surgery_uuid, current_user=current_user)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


