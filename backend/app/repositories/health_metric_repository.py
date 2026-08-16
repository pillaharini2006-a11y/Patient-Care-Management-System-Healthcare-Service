"""Data access for `HealthMetric` (Module 14)."""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import joinedload

from app.models.enums import MetricType
from app.models.reports import HealthMetric
from app.repositories.base import BaseRepository


class HealthMetricRepository(BaseRepository[HealthMetric]):
    model = HealthMetric

    def list_by_patient(
        self, *, patient_id: int, metric_type: MetricType | None, limit: int, offset: int
    ) -> tuple[list[HealthMetric], int]:
        conditions = [HealthMetric.patient_id == patient_id]
        if metric_type is not None:
            conditions.append(HealthMetric.metric_type == metric_type)

        count_stmt = select(func.count(HealthMetric.id)).where(*conditions)
        page_stmt = select(HealthMetric).options(joinedload(HealthMetric.recorder)).where(*conditions)

        total = self.db.execute(count_stmt).scalar_one()
        page_stmt = page_stmt.order_by(HealthMetric.recorded_at.desc()).limit(limit).offset(offset)
        items = list(self.db.execute(page_stmt).unique().scalars().all())
        return items, total
