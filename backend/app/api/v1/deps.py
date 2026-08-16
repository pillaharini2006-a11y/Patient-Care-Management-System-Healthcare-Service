"""Shared FastAPI dependencies: DB session, repository/service factories,
current-user resolution, and role-based route guards.

This is the dependency-injection composition root (BACKEND_ARCHITECTURE.md
§6/§7): every router gets its repositories and services exclusively through
`Depends()` chains defined here, never by constructing them directly.
"""

from __future__ import annotations

from collections.abc import Generator

from fastapi import Depends
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.exceptions import AuthenticationError, PermissionDeniedError
from app.core.security import decode_access_token
from app.db.session import get_db as _get_db
from app.models.enums import UserRole
from app.models.user import User
from app.repositories.appointment_repository import AppointmentRepository
from app.repositories.doctor_availability_repository import DoctorAvailabilityRepository
from app.repositories.password_reset_token_repository import PasswordResetTokenRepository
from app.repositories.refresh_token_repository import RefreshTokenRepository
from app.repositories.user_activity_log_repository import UserActivityLogRepository
from app.repositories.doctor_repository import DoctorRepository
from app.repositories.health_metric_repository import HealthMetricRepository
from app.repositories.medical_record_repository import DiagnosisRepository, MedicalRecordRepository
from app.repositories.patient_repository import PatientRepository
from app.repositories.analytics_repository import AnalyticsRepository
from app.repositories.chat_repository import ChatConversationRepository, ChatMessageRepository
from app.repositories.file_repository import FileRepository
from app.repositories.medicine_repository import MedicineRepository
from app.repositories.notification_repository import NotificationRepository
from app.repositories.prescription_repository import PrescriptionRepository
from app.repositories.report_repository import MedicalReportRepository, SurgeryHistoryRepository
from app.repositories.user_repository import UserRepository
from app.services.analytics_service import AnalyticsService
from app.services.appointment_service import AppointmentService
from app.services.auth_service import AuthService
from app.services.chat_service import ChatService
from app.services.dashboard_service import DashboardService
from app.services.doctor_service import DoctorService
from app.services.file_service import FileService
from app.services.health_metric_service import HealthMetricService
from app.services.medical_record_service import MedicalRecordService
from app.services.medicine_service import MedicineService
from app.services.notification_service import NotificationService
from app.services.patient_service import PatientService
from app.services.prescription_service import PrescriptionService
from app.services.report_service import ReportService
from app.services.user_service import UserService
from app.services.ocr_service import OCRService
from app.utils.file_storage import LocalFileStorage

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login", auto_error=False)


def get_db() -> Generator[Session, None, None]:
    """Request-scoped DB session (re-exported from `app.db.session`)."""
    yield from _get_db()


def get_user_repository(db: Session = Depends(get_db)) -> UserRepository:
    """Provide a `UserRepository` bound to the current request's session."""
    return UserRepository(db)


def get_refresh_token_repository(db: Session = Depends(get_db)) -> RefreshTokenRepository:
    """Provide a `RefreshTokenRepository` bound to the current request's session."""
    return RefreshTokenRepository(db)


def get_password_reset_token_repository(db: Session = Depends(get_db)) -> PasswordResetTokenRepository:
    """Provide a `PasswordResetTokenRepository` bound to the current request's session."""
    return PasswordResetTokenRepository(db)


def get_user_activity_log_repository(db: Session = Depends(get_db)) -> UserActivityLogRepository:
    """Provide a `UserActivityLogRepository` bound to the current request's session."""
    return UserActivityLogRepository(db)


def get_auth_service(
    user_repository: UserRepository = Depends(get_user_repository),
    refresh_token_repository: RefreshTokenRepository = Depends(get_refresh_token_repository),
    password_reset_token_repository: PasswordResetTokenRepository = Depends(get_password_reset_token_repository),
    activity_log_repository: UserActivityLogRepository = Depends(get_user_activity_log_repository),
    settings: Settings = Depends(get_settings),
) -> AuthService:
    """Provide an `AuthService` wired with request-scoped repositories."""
    return AuthService(
        user_repository=user_repository,
        refresh_token_repository=refresh_token_repository,
        password_reset_token_repository=password_reset_token_repository,
        activity_log_repository=activity_log_repository,
        settings=settings,
    )


def get_user_service(
    user_repository: UserRepository = Depends(get_user_repository),
    refresh_token_repository: RefreshTokenRepository = Depends(get_refresh_token_repository),
    activity_log_repository: UserActivityLogRepository = Depends(get_user_activity_log_repository),
) -> UserService:
    """Provide a `UserService` wired with request-scoped repositories."""
    return UserService(
        user_repository=user_repository,
        refresh_token_repository=refresh_token_repository,
        activity_log_repository=activity_log_repository,
    )


from app.services.email_service import EmailService

_email_service_instance: EmailService | None = None


def get_email_service() -> EmailService:
    """Provide a singleton instance of EmailService."""
    global _email_service_instance
    if _email_service_instance is None:
        _email_service_instance = EmailService()
    return _email_service_instance


def get_doctor_repository(db: Session = Depends(get_db)) -> DoctorRepository:
    """Provide a `DoctorRepository` bound to the current request's session."""
    return DoctorRepository(db)


def get_doctor_service(
    doctor_repository: DoctorRepository = Depends(get_doctor_repository),
    user_repository: UserRepository = Depends(get_user_repository),
    email_service: EmailService = Depends(get_email_service),
) -> DoctorService:
    """Provide a `DoctorService` wired with request-scoped repositories and email service."""
    return DoctorService(
        doctor_repository=doctor_repository,
        user_repository=user_repository,
        email_service=email_service,
    )



def get_patient_repository(db: Session = Depends(get_db)) -> PatientRepository:
    """Provide a `PatientRepository` bound to the current request's session."""
    return PatientRepository(db)


def get_patient_service(patient_repository: PatientRepository = Depends(get_patient_repository)) -> PatientService:
    """Provide a `PatientService` wired with a request-scoped repository."""
    return PatientService(patient_repository=patient_repository)


def get_appointment_repository(db: Session = Depends(get_db)) -> AppointmentRepository:
    """Provide an `AppointmentRepository` bound to the current request's session."""
    return AppointmentRepository(db)


def get_doctor_availability_repository(db: Session = Depends(get_db)) -> DoctorAvailabilityRepository:
    """Provide a `DoctorAvailabilityRepository` bound to the current request's session."""
    return DoctorAvailabilityRepository(db)


def get_notification_repository(db: Session = Depends(get_db)) -> NotificationRepository:
    return NotificationRepository(db)


def get_appointment_service(
    appointment_repository: AppointmentRepository = Depends(get_appointment_repository),
    patient_repository: PatientRepository = Depends(get_patient_repository),
    doctor_repository: DoctorRepository = Depends(get_doctor_repository),
    availability_repository: DoctorAvailabilityRepository = Depends(get_doctor_availability_repository),
    notification_repository: NotificationRepository = Depends(get_notification_repository),
) -> AppointmentService:
    """Provide an `AppointmentService` wired with request-scoped repositories."""
    return AppointmentService(
        appointment_repository=appointment_repository,
        patient_repository=patient_repository,
        doctor_repository=doctor_repository,
        availability_repository=availability_repository,
        notification_repository=notification_repository,
    )


def get_medical_record_repository(db: Session = Depends(get_db)) -> MedicalRecordRepository:
    return MedicalRecordRepository(db)


def get_diagnosis_repository(db: Session = Depends(get_db)) -> DiagnosisRepository:
    return DiagnosisRepository(db)


def get_medical_record_service(
    record_repository: MedicalRecordRepository = Depends(get_medical_record_repository),
    diagnosis_repository: DiagnosisRepository = Depends(get_diagnosis_repository),
    patient_repository: PatientRepository = Depends(get_patient_repository),
    doctor_repository: DoctorRepository = Depends(get_doctor_repository),
    appointment_repository: AppointmentRepository = Depends(get_appointment_repository),
) -> MedicalRecordService:
    return MedicalRecordService(
        record_repository=record_repository,
        diagnosis_repository=diagnosis_repository,
        patient_repository=patient_repository,
        doctor_repository=doctor_repository,
        appointment_repository=appointment_repository,
    )


def get_prescription_repository(db: Session = Depends(get_db)) -> PrescriptionRepository:
    return PrescriptionRepository(db)


def get_prescription_service(
    prescription_repository: PrescriptionRepository = Depends(get_prescription_repository),
    patient_repository: PatientRepository = Depends(get_patient_repository),
    doctor_repository: DoctorRepository = Depends(get_doctor_repository),
    appointment_repository: AppointmentRepository = Depends(get_appointment_repository),
) -> PrescriptionService:
    return PrescriptionService(
        prescription_repository=prescription_repository,
        patient_repository=patient_repository,
        doctor_repository=doctor_repository,
        appointment_repository=appointment_repository,
    )


def get_health_metric_repository(db: Session = Depends(get_db)) -> HealthMetricRepository:
    return HealthMetricRepository(db)


def get_health_metric_service(
    metric_repository: HealthMetricRepository = Depends(get_health_metric_repository),
    patient_repository: PatientRepository = Depends(get_patient_repository),
    doctor_repository: DoctorRepository = Depends(get_doctor_repository),
    appointment_repository: AppointmentRepository = Depends(get_appointment_repository),
) -> HealthMetricService:
    return HealthMetricService(
        metric_repository=metric_repository,
        patient_repository=patient_repository,
        doctor_repository=doctor_repository,
        appointment_repository=appointment_repository,
    )


def get_medical_report_repository(db: Session = Depends(get_db)) -> MedicalReportRepository:
    return MedicalReportRepository(db)


def get_surgery_history_repository(db: Session = Depends(get_db)) -> SurgeryHistoryRepository:
    return SurgeryHistoryRepository(db)


def get_report_service(
    report_repository: MedicalReportRepository = Depends(get_medical_report_repository),
    surgery_repository: SurgeryHistoryRepository = Depends(get_surgery_history_repository),
    patient_repository: PatientRepository = Depends(get_patient_repository),
    doctor_repository: DoctorRepository = Depends(get_doctor_repository),
    appointment_repository: AppointmentRepository = Depends(get_appointment_repository),
) -> ReportService:
    return ReportService(
        report_repository=report_repository,
        surgery_repository=surgery_repository,
        patient_repository=patient_repository,
        doctor_repository=doctor_repository,
        appointment_repository=appointment_repository,
    )


def get_analytics_repository(db: Session = Depends(get_db)) -> AnalyticsRepository:
    return AnalyticsRepository(db)


def get_analytics_service(analytics_repository: AnalyticsRepository = Depends(get_analytics_repository)) -> AnalyticsService:
    return AnalyticsService(analytics_repository=analytics_repository)


def get_notification_service(
    notification_repository: NotificationRepository = Depends(get_notification_repository),
    user_repository: UserRepository = Depends(get_user_repository),
) -> NotificationService:
    return NotificationService(notification_repository=notification_repository, user_repository=user_repository)


def get_chat_conversation_repository(db: Session = Depends(get_db)) -> ChatConversationRepository:
    return ChatConversationRepository(db)


def get_chat_message_repository(db: Session = Depends(get_db)) -> ChatMessageRepository:
    return ChatMessageRepository(db)


def get_chat_service(
    conversation_repository: ChatConversationRepository = Depends(get_chat_conversation_repository),
    message_repository: ChatMessageRepository = Depends(get_chat_message_repository),
    doctor_service: DoctorService = Depends(get_doctor_service),
    appointment_service: AppointmentService = Depends(get_appointment_service),
    medical_record_service: MedicalRecordService = Depends(get_medical_record_service),
    prescription_service: PrescriptionService = Depends(get_prescription_service),
    health_metric_service: HealthMetricService = Depends(get_health_metric_service),
    analytics_service: AnalyticsService = Depends(get_analytics_service),
    settings: Settings = Depends(get_settings),
) -> ChatService:
    return ChatService(
        conversation_repository=conversation_repository,
        message_repository=message_repository,
        doctor_service=doctor_service,
        appointment_service=appointment_service,
        medical_record_service=medical_record_service,
        prescription_service=prescription_service,
        health_metric_service=health_metric_service,
        analytics_service=analytics_service,
        settings=settings,
    )


def get_file_repository(db: Session = Depends(get_db)) -> FileRepository:
    return FileRepository(db)


def get_local_file_storage(settings: Settings = Depends(get_settings)) -> LocalFileStorage:
    return LocalFileStorage(settings=settings)


def get_file_service(
    file_repository: FileRepository = Depends(get_file_repository),
    medical_record_repository: MedicalRecordRepository = Depends(get_medical_record_repository),
    doctor_repository: DoctorRepository = Depends(get_doctor_repository),
    appointment_repository: AppointmentRepository = Depends(get_appointment_repository),
    storage: LocalFileStorage = Depends(get_local_file_storage),
) -> FileService:
    return FileService(
        file_repository=file_repository,
        medical_record_repository=medical_record_repository,
        doctor_repository=doctor_repository,
        appointment_repository=appointment_repository,
        storage=storage,
    )


def get_medicine_repository(db: Session = Depends(get_db)) -> MedicineRepository:
    return MedicineRepository(db)


def get_medicine_service(
    medicine_repository: MedicineRepository = Depends(get_medicine_repository),
) -> MedicineService:
    return MedicineService(medicine_repository=medicine_repository)


def get_dashboard_service(
    user_repository: UserRepository = Depends(get_user_repository),
    doctor_repository: DoctorRepository = Depends(get_doctor_repository),
    patient_repository: PatientRepository = Depends(get_patient_repository),
    appointment_repository: AppointmentRepository = Depends(get_appointment_repository),
    notification_repository: NotificationRepository = Depends(get_notification_repository),
    prescription_repository: PrescriptionRepository = Depends(get_prescription_repository),
    health_metric_repository: HealthMetricRepository = Depends(get_health_metric_repository),
    analytics_service: AnalyticsService = Depends(get_analytics_service),
) -> DashboardService:
    return DashboardService(
        user_repository=user_repository,
        doctor_repository=doctor_repository,
        patient_repository=patient_repository,
        appointment_repository=appointment_repository,
        notification_repository=notification_repository,
        prescription_repository=prescription_repository,
        health_metric_repository=health_metric_repository,
        analytics_service=analytics_service,
    )


_ocr_service_instance: OCRService | None = None


def get_ocr_service() -> OCRService:
    """Provide a singleton instance of OCRService."""
    global _ocr_service_instance
    if _ocr_service_instance is None:
        _ocr_service_instance = OCRService()
    return _ocr_service_instance


def get_current_user(
    token: str | None = Depends(oauth2_scheme),
    user_repository: UserRepository = Depends(get_user_repository),
) -> User:
    """Resolve the authenticated user from a bearer access token.

    Re-checks `is_active` against the database on every call — the JWT's
    `role` claim is a hint for the token's own use, not a standalone trust
    boundary (ARCHITECTURE.md §5): a deactivated account is rejected
    immediately rather than waiting for the access token to expire.

    Args:
        token: The bearer token extracted from the `Authorization` header,
            or None if absent.
        user_repository: Injected repository for the user lookup.

    Returns:
        The authenticated, active `User`.

    Raises:
        AuthenticationError: If no token was supplied, it fails to decode,
            or it no longer maps to an active account.
    """
    if token is None:
        raise AuthenticationError("Not authenticated")

    payload = decode_access_token(token)
    user = user_repository.get_by_id(payload.user_id)
    if user is None or not user.is_active:
        raise AuthenticationError("Not authenticated")
    return user


def require_role(*allowed_roles: UserRole):
    """Dependency factory enforcing route-level RBAC (Layer 1 of 2).

    This only answers "can this role ever call this endpoint" — it cannot
    stop a doctor from accessing another doctor's patient by id. That
    finer-grained check is Layer 2, performed inside each service via
    `app.core.authorization.ensure_owner` once the resource is loaded
    (BACKEND_ARCHITECTURE.md §5).

    Args:
        *allowed_roles: Roles permitted to call the decorated endpoint.

    Returns:
        A FastAPI dependency that resolves the current user and raises
        `PermissionDeniedError` if their role isn't in `allowed_roles`.
    """

    def _dependency(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role not in allowed_roles:
            raise PermissionDeniedError("You do not have permission to perform this action")
        return current_user

    return _dependency


# Pre-built guards for the three roles this system has (ARCHITECTURE.md's
# Admin/Doctor/Patient model). Every future router should use these —
# `Depends(require_admin)`, etc. — rather than calling `require_role(...)`
# ad hoc per endpoint, so the same role sets can't drift or be mistyped
# across modules (see docs/AUTHORIZATION_GUIDE.md).
require_admin = require_role(UserRole.admin)
require_doctor = require_role(UserRole.doctor)
require_patient = require_role(UserRole.patient)
require_admin_or_doctor = require_role(UserRole.admin, UserRole.doctor)
