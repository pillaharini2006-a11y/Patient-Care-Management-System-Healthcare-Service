"""Read-only aggregate queries for admin analytics (Module 16).

Pure reporting queries — no business rules, no ownership decisions
(BACKEND_ARCHITECTURE.md §6). Every method returns simple label/count
pairs the service passes straight through to the response schema.
"""

from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.appointment import Appointment
from app.models.profile import DoctorProfile, PatientProfile


class AnalyticsRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def appointments_by_status(self) -> list[tuple[str, int]]:
        stmt = select(Appointment.status, func.count(Appointment.id)).group_by(Appointment.status)
        return [(status.value, count) for status, count in self.db.execute(stmt).all()]

    def appointments_by_day(self, *, days: int) -> list[tuple[date, int]]:
        since = date.today() - timedelta(days=days)
        day_col = func.date(Appointment.scheduled_at)
        stmt = (
            select(day_col, func.count(Appointment.id))
            .where(day_col >= since)
            .group_by(day_col)
            .order_by(day_col)
        )
        return list(self.db.execute(stmt).all())

    def patients_by_gender(self) -> list[tuple[str, int]]:
        stmt = select(PatientProfile.gender, func.count(PatientProfile.id)).group_by(PatientProfile.gender)
        return [(gender.value, count) for gender, count in self.db.execute(stmt).all()]

    def patients_by_blood_group(self) -> list[tuple[str, int]]:
        stmt = select(PatientProfile.blood_group, func.count(PatientProfile.id)).group_by(PatientProfile.blood_group)
        return [(bg.value, count) for bg, count in self.db.execute(stmt).all()]

    def doctors_by_specialization(self) -> list[tuple[str, int]]:
        stmt = select(DoctorProfile.specialization, func.count(DoctorProfile.id)).group_by(DoctorProfile.specialization)
        return list(self.db.execute(stmt).all())
