"""Aggregates every domain router under a single `/api/v1` prefix.

Each domain module (auth, users, doctors, patients, appointments, medical
records, ...) registers its own `APIRouter` here via
`api_router.include_router(...)` as that module is built, per the module
order in `ARCHITECTURE.md`'s workflow. `app.main.create_app` mounts this
single aggregated router once, under `settings.API_V1_PREFIX`.
"""

from fastapi import APIRouter

from app.api.v1.endpoints import (
    admin,
    analytics,
    appointments,
    auth,
    chat,
    dashboard,
    doctors,
    files,
    health_metrics,
    medical_records,
    medicines,
    notifications,
    ocr,
    patients,
    prescriptions,
    reports,
)

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(admin.router)
api_router.include_router(doctors.router)
api_router.include_router(patients.router)
api_router.include_router(appointments.router)
api_router.include_router(medical_records.router)
api_router.include_router(prescriptions.router)
api_router.include_router(health_metrics.router)
api_router.include_router(medicines.router)
api_router.include_router(reports.router)
api_router.include_router(reports.surgery_router)
api_router.include_router(analytics.router)
api_router.include_router(notifications.router)
api_router.include_router(chat.router)
api_router.include_router(files.router)
api_router.include_router(dashboard.router)
api_router.include_router(ocr.router)
