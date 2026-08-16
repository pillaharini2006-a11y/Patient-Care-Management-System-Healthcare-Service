"""Unit test for AnalyticsService — repository mocked, no database required."""

from __future__ import annotations

from datetime import date
from unittest.mock import MagicMock

from app.services.analytics_service import AnalyticsService


def test_get_summary_maps_repository_tuples_into_schema_objects() -> None:
    repo = MagicMock()
    repo.appointments_by_status.return_value = [("scheduled", 3), ("completed", 5)]
    repo.appointments_by_day.return_value = [(date(2026, 1, 1), 2)]
    repo.patients_by_gender.return_value = [("female", 4)]
    repo.patients_by_blood_group.return_value = [("O+", 2)]
    repo.doctors_by_specialization.return_value = [("Cardiology", 1)]

    summary = AnalyticsService(analytics_repository=repo).get_summary(days=30)

    assert summary.appointments_by_status[0].label == "scheduled"
    assert summary.appointments_by_status[0].count == 3
    assert summary.appointments_by_day[0].date == date(2026, 1, 1)
    assert summary.patients_by_gender[0].label == "female"
    assert summary.doctors_by_specialization[0].label == "Cardiology"
