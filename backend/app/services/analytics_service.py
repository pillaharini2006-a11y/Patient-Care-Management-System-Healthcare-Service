"""Analytics business logic (Module 16). Admin-only — enforced at the route."""

from __future__ import annotations

from app.repositories.analytics_repository import AnalyticsRepository
from app.schemas.analytics import AnalyticsSummary, DateCount, LabelCount


class AnalyticsService:
    def __init__(self, *, analytics_repository: AnalyticsRepository) -> None:
        self._analytics = analytics_repository

    def get_summary(self, *, days: int = 30) -> AnalyticsSummary:
        return AnalyticsSummary(
            appointments_by_status=[LabelCount(label=label, count=count) for label, count in self._analytics.appointments_by_status()],
            appointments_by_day=[DateCount(date=d, count=count) for d, count in self._analytics.appointments_by_day(days=days)],
            patients_by_gender=[LabelCount(label=label, count=count) for label, count in self._analytics.patients_by_gender()],
            patients_by_blood_group=[LabelCount(label=label, count=count) for label, count in self._analytics.patients_by_blood_group()],
            doctors_by_specialization=[LabelCount(label=label, count=count) for label, count in self._analytics.doctors_by_specialization()],
        )
