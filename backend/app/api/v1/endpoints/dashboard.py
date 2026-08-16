"""Unified dashboard summary endpoint (Module 20).

One route, dispatched by the caller's own role — mirrors how `/auth/me`
and `/doctors/me`/`/patients/me` already work, rather than three separate
routes each individually guarded by the same role check.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.v1.deps import get_current_user, get_dashboard_service
from app.core.exceptions import ValidationError
from app.models.enums import UserRole
from app.models.user import User
from app.schemas.dashboard import AdminDashboardSummary, DoctorDashboardSummary, PatientDashboardSummary
from app.services.dashboard_service import DashboardService

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("/summary", response_model=AdminDashboardSummary | DoctorDashboardSummary | PatientDashboardSummary)
def get_my_dashboard_summary(
    current_user: User = Depends(get_current_user),
    service: DashboardService = Depends(get_dashboard_service),
) -> AdminDashboardSummary | DoctorDashboardSummary | PatientDashboardSummary:
    if current_user.role == UserRole.admin:
        return service.get_admin_summary(current_user=current_user)
    if current_user.role == UserRole.doctor:
        return service.get_doctor_summary(current_user=current_user)
    if current_user.role == UserRole.patient:
        return service.get_patient_summary(current_user=current_user)
    raise ValidationError("Unknown role")
