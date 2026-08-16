"""Per-role dashboard aggregation (Module 20).

Deliberately thin: every number here comes from a repository/service
method that already existed for its own module (users, doctors,
patients, appointments, notifications, prescriptions, health metrics,
analytics). This service only composes those calls into one response so
each Streamlit dashboard page can make a single request instead of
3-4 separate ones. No new SQL is written here.
"""

from __future__ import annotations

from datetime import datetime, timezone

from app.core.exceptions import NotFoundError
from app.models.enums import AppointmentStatus
from app.models.user import User
from app.repositories.appointment_repository import AppointmentRepository
from app.repositories.doctor_repository import DoctorRepository
from app.repositories.health_metric_repository import HealthMetricRepository
from app.repositories.notification_repository import NotificationRepository
from app.repositories.patient_repository import PatientRepository
from app.repositories.prescription_repository import PrescriptionRepository
from app.repositories.user_repository import UserRepository
from app.schemas.appointment import AppointmentOut, AppointmentPatientView
from app.schemas.dashboard import AdminDashboardSummary, DoctorDashboardSummary, PatientDashboardSummary
from app.schemas.health_metric import HealthMetricOut
from app.schemas.prescription import PrescriptionOut
from app.services.analytics_service import AnalyticsService

_UPCOMING_STATUSES = (AppointmentStatus.scheduled, AppointmentStatus.confirmed, AppointmentStatus.checked_in)
_RECENT_N = 5


def _as_utc(value: datetime) -> datetime:
    """Normalize a possibly-naive `scheduled_at` to UTC-aware for comparison.

    Matches the convention in `AppointmentService` — MySQL's `DATETIME`
    round-trips as naive; every stored value is UTC by convention.
    """
    return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)


class DashboardService:
    def __init__(
        self,
        *,
        user_repository: UserRepository,
        doctor_repository: DoctorRepository,
        patient_repository: PatientRepository,
        appointment_repository: AppointmentRepository,
        notification_repository: NotificationRepository,
        prescription_repository: PrescriptionRepository,
        health_metric_repository: HealthMetricRepository,
        analytics_service: AnalyticsService,
    ) -> None:
        self._users = user_repository
        self._doctors = doctor_repository
        self._patients = patient_repository
        self._appointments = appointment_repository
        self._notifications = notification_repository
        self._prescriptions = prescription_repository
        self._health_metrics = health_metric_repository
        self._analytics = analytics_service

    def get_admin_summary(self, *, current_user: User) -> AdminDashboardSummary:
        _, total_users = self._users.list_filtered(role=None, is_active=None, search=None, limit=1, offset=0)
        _, total_doctors = self._doctors.list_filtered(specialization=None, search=None, limit=1, offset=0)
        _, total_patients = self._patients.list_filtered(search=None, limit=1, offset=0)
        summary = self._analytics.get_summary(days=7)
        return AdminDashboardSummary(
            total_users=total_users,
            total_doctors=total_doctors,
            total_patients=total_patients,
            unread_notifications=self._notifications.unread_count(user_id=current_user.id),
            appointments_by_status=summary.appointments_by_status,
            appointments_last_7_days=summary.appointments_by_day,
        )

    def get_doctor_summary(self, *, current_user: User) -> DoctorDashboardSummary:
        doctor_profile = self._doctors.get_by_user_id(current_user.id)
        if doctor_profile is None:
            raise NotFoundError("Doctor profile not found")

        now = datetime.now(timezone.utc)
        today = now.date()
        today_count = 0
        pending_count = 0
        upcoming: list = []
        for status in _UPCOMING_STATUSES:
            appointments, _ = self._appointments.list_by_doctor(doctor_id=doctor_profile.id, status=status, limit=50, offset=0)
            for appt in appointments:
                scheduled_at = _as_utc(appt.scheduled_at)
                if scheduled_at.date() == today:
                    today_count += 1
                if status == AppointmentStatus.scheduled:
                    pending_count += 1
                if scheduled_at >= now:
                    upcoming.append(appt)

        upcoming.sort(key=lambda a: _as_utc(a.scheduled_at))
        return DoctorDashboardSummary(
            is_active=doctor_profile.user.is_active,
            consultation_fee=float(doctor_profile.consultation_fee) if doctor_profile.consultation_fee is not None else None,
            today_appointment_count=today_count,
            pending_confirmation_count=pending_count,
            unread_notifications=self._notifications.unread_count(user_id=current_user.id),
            upcoming_appointments=[AppointmentOut.from_model(a) for a in upcoming[:_RECENT_N]],
        )

    def get_patient_summary(self, *, current_user: User) -> PatientDashboardSummary:
        patient_profile = self._patients.get_by_user_id(current_user.id)
        if patient_profile is None:
            raise NotFoundError("Patient profile not found")

        now = datetime.now(timezone.utc)
        next_appointment = None
        soonest: list = []
        for status in _UPCOMING_STATUSES:
            appointments, _ = self._appointments.list_by_patient(patient_id=patient_profile.id, status=status, limit=50, offset=0)
            for appt in appointments:
                if _as_utc(appt.scheduled_at) >= now:
                    soonest.append(appt)
        if soonest:
            soonest.sort(key=lambda a: _as_utc(a.scheduled_at))
            next_appointment = AppointmentPatientView.from_model(soonest[0])

        prescriptions, _ = self._prescriptions.list_by_patient(patient_id=patient_profile.id, limit=_RECENT_N, offset=0)
        metrics, _ = self._health_metrics.list_by_patient(
            patient_id=patient_profile.id, metric_type=None, limit=_RECENT_N, offset=0
        )
        return PatientDashboardSummary(
            blood_group=patient_profile.blood_group.value,
            has_emergency_contact=bool(patient_profile.emergency_contact_name and patient_profile.emergency_contact_phone),
            unread_notifications=self._notifications.unread_count(user_id=current_user.id),
            next_appointment=next_appointment,
            recent_prescriptions=[PrescriptionOut.from_model(p) for p in prescriptions],
            recent_health_metrics=[HealthMetricOut.from_model(m) for m in metrics],
        )
