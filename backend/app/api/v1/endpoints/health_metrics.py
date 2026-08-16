"""Health metric endpoints (Module 14). Route order: `/mine` and
`/patient/{patient_uuid}` before nothing else conflicts (no `/{uuid}` route)."""

from __future__ import annotations

import uuid as uuid_pkg

from fastapi import APIRouter, Depends, status

from app.api.v1.deps import get_health_metric_service, require_admin_or_doctor, require_doctor, require_patient
from app.models.enums import MetricType
from app.models.user import User
from app.schemas.common import PaginatedResponse
from app.schemas.health_metric import HealthMetricCreateRequest, HealthMetricOut
from app.services.health_metric_service import HealthMetricService
from app.utils.pagination import PaginationParams, pagination_params

router = APIRouter(prefix="/health-metrics", tags=["health-metrics"])


@router.post("/mine", response_model=HealthMetricOut, status_code=status.HTTP_201_CREATED)
def record_my_metric(
    payload: HealthMetricCreateRequest,
    current_user: User = Depends(require_patient),
    service: HealthMetricService = Depends(get_health_metric_service),
) -> HealthMetricOut:
    return HealthMetricOut.from_model(service.record_own(payload, current_user=current_user))


@router.get("/mine", response_model=PaginatedResponse[HealthMetricOut])
def list_my_metrics(
    metric_type: MetricType | None = None,
    pagination: PaginationParams = Depends(pagination_params),
    current_user: User = Depends(require_patient),
    service: HealthMetricService = Depends(get_health_metric_service),
) -> PaginatedResponse[HealthMetricOut]:
    items, total = service.list_my_metrics(
        current_user=current_user, metric_type=metric_type, limit=pagination.limit, offset=pagination.offset
    )
    return PaginatedResponse[HealthMetricOut](
        items=[HealthMetricOut.from_model(m) for m in items], total=total, limit=pagination.limit, offset=pagination.offset
    )


@router.post("/patient/{patient_uuid}", response_model=HealthMetricOut, status_code=status.HTTP_201_CREATED, dependencies=[Depends(require_doctor)])
def record_patient_metric(
    patient_uuid: uuid_pkg.UUID,
    payload: HealthMetricCreateRequest,
    current_user: User = Depends(require_doctor),
    service: HealthMetricService = Depends(get_health_metric_service),
) -> HealthMetricOut:
    return HealthMetricOut.from_model(service.record_for_patient(patient_uuid, payload, current_user=current_user))


@router.get("/patient/{patient_uuid}", response_model=PaginatedResponse[HealthMetricOut])
def list_patient_metrics(
    patient_uuid: uuid_pkg.UUID,
    metric_type: MetricType | None = None,
    pagination: PaginationParams = Depends(pagination_params),
    current_user: User = Depends(require_admin_or_doctor),
    service: HealthMetricService = Depends(get_health_metric_service),
) -> PaginatedResponse[HealthMetricOut]:
    items, total = service.list_patient_metrics(
        patient_uuid, current_user=current_user, metric_type=metric_type, limit=pagination.limit, offset=pagination.offset
    )
    return PaginatedResponse[HealthMetricOut](
        items=[HealthMetricOut.from_model(m) for m in items], total=total, limit=pagination.limit, offset=pagination.offset
    )
