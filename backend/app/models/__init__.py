"""Import every model so app.db.base.Base.metadata is fully populated for
Alembic autogenerate (`target_metadata = Base.metadata` in alembic/env.py)."""

from app.models.appointment import Appointment
from app.models.audit import AuditLog, UserActivityLog
from app.models.chat import ChatConversation, ChatMessage
from app.models.file import File
from app.models.hospital import DoctorAvailability, HospitalInformation
from app.models.medical_record import Diagnosis, MedicalRecord, Prescription, PrescriptionItem
from app.models.medicine import Medicine
from app.models.notification import Notification
from app.models.profile import AdminProfile, DoctorProfile, PatientProfile
from app.models.reports import HealthMetric, MedicalReport, SurgeryHistory
from app.models.security import PasswordResetToken, RefreshToken
from app.models.user import User

__all__ = [
    "User",
    "AdminProfile",
    "DoctorProfile",
    "PatientProfile",
    "HospitalInformation",
    "DoctorAvailability",
    "Appointment",
    "MedicalRecord",
    "Diagnosis",
    "Prescription",
    "PrescriptionItem",
    "File",
    "MedicalReport",
    "SurgeryHistory",
    "HealthMetric",
    "Medicine",
    "Notification",
    "ChatConversation",
    "ChatMessage",
    "AuditLog",
    "UserActivityLog",
    "RefreshToken",
    "PasswordResetToken",
]
