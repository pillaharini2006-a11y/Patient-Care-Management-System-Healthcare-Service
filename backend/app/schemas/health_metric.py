"""Health metric DTOs (Module 14)."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import MetricType
from app.models.reports import HealthMetric


class HealthMetricCreateRequest(BaseModel):
    metric_type: MetricType
    value: float = Field(gt=0)
    unit: str = Field(min_length=1, max_length=20)
    recorded_at: datetime | None = None
    notes: str | None = Field(default=None, max_length=255)


class HealthMetricOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    metric_type: MetricType
    value: float
    unit: str
    recorded_at: datetime
    notes: str | None
    recorded_by_name: str | None
    created_at: datetime

    @classmethod
    def from_model(cls, metric: HealthMetric) -> "HealthMetricOut":
        return cls(
            metric_type=metric.metric_type,
            value=float(metric.value),
            unit=metric.unit,
            recorded_at=metric.recorded_at,
            notes=metric.notes,
            recorded_by_name=metric.recorder.full_name if metric.recorder else None,
            created_at=metric.created_at,
        )
