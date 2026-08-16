import enum


class UserRole(str, enum.Enum):
    admin = "admin"
    doctor = "doctor"
    patient = "patient"


class GenderType(str, enum.Enum):
    male = "male"
    female = "female"
    other = "other"
    prefer_not_to_say = "prefer_not_to_say"


class BloodGroupType(str, enum.Enum):
    a_pos = "A+"
    a_neg = "A-"
    b_pos = "B+"
    b_neg = "B-"
    ab_pos = "AB+"
    ab_neg = "AB-"
    o_pos = "O+"
    o_neg = "O-"
    unknown = "unknown"


class AppointmentStatus(str, enum.Enum):
    """Appointment lifecycle (Module 11).

    `scheduled` replaces the original `pending` value (renamed, not added,
    via `ALTER TYPE ... RENAME VALUE` in
    alembic/versions/0004_appointment_status_expansion.py) to match the
    booking workflow's actual first state. `checked_in` and `rescheduled`
    are new. Terminal states (no further transitions accepted by
    `AppointmentService`): `completed`, `cancelled`, `no_show`.
    """

    scheduled = "scheduled"
    confirmed = "confirmed"
    checked_in = "checked_in"
    completed = "completed"
    cancelled = "cancelled"
    no_show = "no_show"
    rescheduled = "rescheduled"


class AppointmentType(str, enum.Enum):
    regular = "regular"
    follow_up = "follow_up"


class DiagnosisStatus(str, enum.Enum):
    active = "active"
    resolved = "resolved"
    chronic = "chronic"
    ruled_out = "ruled_out"


class DiagnosisSeverity(str, enum.Enum):
    mild = "mild"
    moderate = "moderate"
    severe = "severe"
    critical = "critical"


class ReportType(str, enum.Enum):
    lab = "lab"
    radiology = "radiology"
    pathology = "pathology"
    cardiology = "cardiology"
    other = "other"


class MetricType(str, enum.Enum):
    blood_pressure_systolic = "blood_pressure_systolic"
    blood_pressure_diastolic = "blood_pressure_diastolic"
    heart_rate = "heart_rate"
    respiratory_rate = "respiratory_rate"
    body_temperature = "body_temperature"
    spo2 = "spo2"
    weight = "weight"
    height = "height"
    bmi = "bmi"
    blood_glucose = "blood_glucose"


class StorageBackendType(str, enum.Enum):
    local = "local"
    s3 = "s3"
    azure_blob = "azure_blob"


class NotificationType(str, enum.Enum):
    appointment_reminder = "appointment_reminder"
    appointment_confirmed = "appointment_confirmed"
    appointment_cancelled = "appointment_cancelled"
    appointment_rescheduled = "appointment_rescheduled"
    new_prescription = "new_prescription"
    new_medical_record = "new_medical_record"
    new_message = "new_message"
    system_alert = "system_alert"


class ChatSenderType(str, enum.Enum):
    user = "user"
    assistant = "assistant"
    system = "system"


class AuditActionType(str, enum.Enum):
    create = "create"
    read = "read"
    update = "update"
    delete = "delete"


class ActivityType(str, enum.Enum):
    login_success = "login_success"
    login_failed = "login_failed"
    logout = "logout"
    password_change = "password_change"
    password_reset_request = "password_reset_request"
    profile_update = "profile_update"
    account_locked = "account_locked"
    account_deactivated = "account_deactivated"
    # Added in Module 8 (User Management) — see docs/DATABASE_DESIGN.md §14
    # and alembic/versions/0003_add_account_reactivated_activity_type.py.
    # Not in the original schema.sql enum; `account_deactivated` already
    # existed but its inverse did not, so reactivation was indistinguishable
    # from any other admin edit in the activity log.
    account_reactivated = "account_reactivated"
