"""Health metric business logic (Module 14)."""

from __future__ import annotations

import uuid as uuid_pkg
from datetime import datetime, timezone

from app.core.exceptions import NotFoundError, PermissionDeniedError
from app.core.logging import get_logger
from app.models.enums import MetricType, UserRole
from app.models.reports import HealthMetric
from app.models.user import User
from app.repositories.appointment_repository import AppointmentRepository
from app.repositories.doctor_repository import DoctorRepository
from app.repositories.health_metric_repository import HealthMetricRepository
from app.repositories.patient_repository import PatientRepository
from app.schemas.health_metric import HealthMetricCreateRequest

logger = get_logger(__name__)


class HealthMetricService:
    def __init__(
        self,
        *,
        metric_repository: HealthMetricRepository,
        patient_repository: PatientRepository,
        doctor_repository: DoctorRepository,
        appointment_repository: AppointmentRepository,
    ) -> None:
        self._metrics = metric_repository
        self._patients = patient_repository
        self._doctors = doctor_repository
        self._appointments = appointment_repository

    def record_own(self, payload: HealthMetricCreateRequest, *, current_user: User) -> HealthMetric:
        patient_profile = self._patients.get_by_user_id(current_user.id)
        if patient_profile is None:
            raise NotFoundError("Patient profile not found")
        return self._record(payload, patient_id=patient_profile.id, recorded_by=current_user.id)

    def record_for_patient(
        self, patient_uuid: uuid_pkg.UUID, payload: HealthMetricCreateRequest, *, current_user: User
    ) -> HealthMetric:
        doctor_profile = self._doctors.get_by_user_id(current_user.id)
        if doctor_profile is None:
            raise NotFoundError("Doctor profile not found")
        patient_profile = self._patients.get_by_uuid(patient_uuid)
        if patient_profile is None:
            raise NotFoundError("Patient not found")
        if not self._appointments.doctor_has_treated_patient(doctor_id=doctor_profile.id, patient_id=patient_profile.id):
            raise PermissionDeniedError("You may only record metrics for patients you have treated")
        return self._record(payload, patient_id=patient_profile.id, recorded_by=current_user.id)

    def _record(self, payload: HealthMetricCreateRequest, *, patient_id: int, recorded_by: int) -> HealthMetric:
        metric = HealthMetric(
            patient_id=patient_id,
            recorded_by=recorded_by,
            metric_type=payload.metric_type,
            value=payload.value,
            unit=payload.unit,
            recorded_at=payload.recorded_at or datetime.now(timezone.utc),
            notes=payload.notes,
        )
        created = self._metrics.create(metric)
        self._metrics.db.commit()
        logger.info("health_metric_recorded", metric_id=created.id, patient_id=patient_id, metric_type=payload.metric_type.value)
        return created

    def list_my_metrics(
        self, *, current_user: User, metric_type: MetricType | None, limit: int, offset: int
    ) -> tuple[list[HealthMetric], int]:
        patient_profile = self._patients.get_by_user_id(current_user.id)
        if patient_profile is None:
            raise NotFoundError("Patient profile not found")
        return self._metrics.list_by_patient(patient_id=patient_profile.id, metric_type=metric_type, limit=limit, offset=offset)

    def list_patient_metrics(
        self, patient_uuid: uuid_pkg.UUID, *, current_user: User, metric_type: MetricType | None, limit: int, offset: int
    ) -> tuple[list[HealthMetric], int]:
        patient_profile = self._patients.get_by_uuid(patient_uuid)
        if patient_profile is None:
            raise NotFoundError("Patient not found")

        if current_user.role == UserRole.admin:
            return self._metrics.list_by_patient(patient_id=patient_profile.id, metric_type=metric_type, limit=limit, offset=offset)

        doctor_profile = self._doctors.get_by_user_id(current_user.id)
        if doctor_profile is None or not self._appointments.doctor_has_treated_patient(
            doctor_id=doctor_profile.id, patient_id=patient_profile.id
        ):
            raise PermissionDeniedError("You may only view metrics for patients you have treated")
        return self._metrics.list_by_patient(patient_id=patient_profile.id, metric_type=metric_type, limit=limit, offset=offset)
