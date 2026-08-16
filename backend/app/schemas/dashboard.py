"""Per-role dashboard summary DTOs (Module 20).

Each summary bundles data the corresponding Streamlit dashboard page
already fetched via 3-4 separate round trips into one endpoint, reusing
existing repository/service methods (no new heavy queries) — see
`app/services/dashboard_service.py`.
"""

from __future__ import annotations

from pydantic import BaseModel

from app.schemas.analytics import DateCount, LabelCount
from app.schemas.appointment import AppointmentOut, AppointmentPatientView
from app.schemas.health_metric import HealthMetricOut
from app.schemas.prescription import PrescriptionOut


class AdminDashboardSummary(BaseModel):
    total_users: int
    total_doctors: int
    total_patients: int
    unread_notifications: int
    appointments_by_status: list[LabelCount]
    appointments_last_7_days: list[DateCount]


class DoctorDashboardSummary(BaseModel):
    is_active: bool
    consultation_fee: float | None
    today_appointment_count: int
    pending_confirmation_count: int
    unread_notifications: int
    upcoming_appointments: list[AppointmentOut]


class PatientDashboardSummary(BaseModel):
    blood_group: str
    has_emergency_contact: bool
    unread_notifications: int
    next_appointment: AppointmentPatientView | None
    recent_prescriptions: list[PrescriptionOut]
    recent_health_metrics: list[HealthMetricOut]
