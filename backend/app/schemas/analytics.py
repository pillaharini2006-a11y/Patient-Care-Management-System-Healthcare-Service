"""Analytics response DTOs (Module 16) — simple label/count series for Plotly charts."""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel


class LabelCount(BaseModel):
    label: str
    count: int


class DateCount(BaseModel):
    date: date
    count: int


class AnalyticsSummary(BaseModel):
    appointments_by_status: list[LabelCount]
    appointments_by_day: list[DateCount]
    patients_by_gender: list[LabelCount]
    patients_by_blood_group: list[LabelCount]
    doctors_by_specialization: list[LabelCount]
