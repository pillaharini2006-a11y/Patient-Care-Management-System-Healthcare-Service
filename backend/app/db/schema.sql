-- =============================================================================
-- Patient Care Management System — HISTORICAL PostgreSQL Schema (Modules 1-5)
--
-- ** NOT THE APPLIED SCHEMA. ** The project migrated its database engine to
-- MySQL at Module 11 (docs/DATABASE_DESIGN.md §15) — this file was never
-- updated for that migration and still describes the original PostgreSQL
-- design (native UUID/INET/JSONB types, GENERATED ALWAYS AS IDENTITY,
-- pgcrypto). It was also never kept in sync with the tables added from
-- Module 6 onward (refresh_tokens, password_reset_tokens, ...) — Alembic
-- migrations have been the actual source of truth for the applied schema
-- since Module 6, not this file. Kept only as a historical reference for
-- the original 20-table normalization/design rationale, which is still
-- accurate; for the current MySQL DDL, read
-- backend/alembic/versions/0001_initial_mysql_schema.py (generated
-- directly from backend/app/models/*.py, which is the actual current
-- source of truth) or docs/DATABASE_DESIGN.md §15.
-- =============================================================================

CREATE EXTENSION IF NOT EXISTS pgcrypto;   -- gen_random_uuid() on PG < 13

-- -----------------------------------------------------------------------------
-- ENUM TYPES
-- -----------------------------------------------------------------------------
CREATE TYPE user_role            AS ENUM ('admin', 'doctor', 'patient');
CREATE TYPE gender_type          AS ENUM ('male', 'female', 'other', 'prefer_not_to_say');
CREATE TYPE blood_group_type     AS ENUM ('A+','A-','B+','B-','AB+','AB-','O+','O-','unknown');
CREATE TYPE appointment_status   AS ENUM ('pending', 'confirmed', 'completed', 'cancelled', 'no_show');
CREATE TYPE appointment_type     AS ENUM ('regular', 'follow_up');
CREATE TYPE diagnosis_status     AS ENUM ('active', 'resolved', 'chronic', 'ruled_out');
CREATE TYPE diagnosis_severity   AS ENUM ('mild', 'moderate', 'severe', 'critical');
CREATE TYPE report_type          AS ENUM ('lab', 'radiology', 'pathology', 'cardiology', 'other');
CREATE TYPE metric_type          AS ENUM (
    'blood_pressure_systolic', 'blood_pressure_diastolic', 'heart_rate',
    'respiratory_rate', 'body_temperature', 'spo2', 'weight', 'height',
    'bmi', 'blood_glucose'
);
CREATE TYPE storage_backend_type AS ENUM ('local', 's3', 'azure_blob');
CREATE TYPE notification_type   AS ENUM (
    'appointment_reminder', 'appointment_confirmed', 'appointment_cancelled',
    'appointment_rescheduled', 'new_prescription', 'new_medical_record',
    'new_message', 'system_alert'
);
CREATE TYPE chat_sender_type     AS ENUM ('user', 'assistant', 'system');
CREATE TYPE audit_action_type    AS ENUM ('create', 'read', 'update', 'delete');
CREATE TYPE activity_type        AS ENUM (
    'login_success', 'login_failed', 'logout', 'password_change',
    'password_reset_request', 'profile_update', 'account_locked',
    'account_deactivated'
);

-- -----------------------------------------------------------------------------
-- Trigger helper: auto-maintain updated_at on every UPDATE
-- -----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION set_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = now();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- =============================================================================
-- IDENTITY
-- =============================================================================

CREATE TABLE users (
    id              BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    uuid            UUID NOT NULL DEFAULT gen_random_uuid(),
    full_name       VARCHAR(150) NOT NULL,
    username        VARCHAR(50)  NOT NULL,
    email           VARCHAR(255) NOT NULL,
    hashed_password VARCHAR(255) NOT NULL,
    role            user_role NOT NULL,
    is_active       BOOLEAN NOT NULL DEFAULT TRUE,
    last_login_at   TIMESTAMPTZ,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    deleted_at      TIMESTAMPTZ,
    CONSTRAINT uq_users_uuid UNIQUE (uuid),
    CONSTRAINT uq_users_username UNIQUE (username),
    CONSTRAINT uq_users_email UNIQUE (email)
);
CREATE INDEX ix_users_role ON users (role);
CREATE TRIGGER trg_users_updated_at BEFORE UPDATE ON users
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TABLE hospital_information (
    id                   BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    uuid                 UUID NOT NULL DEFAULT gen_random_uuid(),
    name                 VARCHAR(200) NOT NULL,
    registration_number  VARCHAR(100),
    address              TEXT NOT NULL,
    city                 VARCHAR(100),
    phone                VARCHAR(20),
    email                VARCHAR(255),
    website              VARCHAR(255),
    established_date     DATE,
    created_at           TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at           TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_hospital_information_uuid UNIQUE (uuid),
    CONSTRAINT uq_hospital_information_registration_number UNIQUE (registration_number)
);
CREATE TRIGGER trg_hospital_information_updated_at BEFORE UPDATE ON hospital_information
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TABLE admin_profiles (
    id            BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    uuid          UUID NOT NULL DEFAULT gen_random_uuid(),
    user_id       BIGINT NOT NULL,
    department    VARCHAR(100),
    access_level  SMALLINT NOT NULL DEFAULT 1,
    phone         VARCHAR(20),
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_admin_profiles_uuid UNIQUE (uuid),
    CONSTRAINT uq_admin_profiles_user_id UNIQUE (user_id),
    CONSTRAINT fk_admin_profiles_user_id_users
        FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE,
    CONSTRAINT ck_admin_profiles_access_level CHECK (access_level BETWEEN 1 AND 3)
);
CREATE TRIGGER trg_admin_profiles_updated_at BEFORE UPDATE ON admin_profiles
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TABLE doctor_profiles (
    id                   BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    uuid                 UUID NOT NULL DEFAULT gen_random_uuid(),
    user_id              BIGINT NOT NULL,
    hospital_id          BIGINT,
    specialization       VARCHAR(100) NOT NULL,
    license_number       VARCHAR(50) NOT NULL,
    years_of_experience  SMALLINT,
    consultation_fee     NUMERIC(10,2),
    phone                VARCHAR(20),
    qualification        VARCHAR(255),
    bio                  TEXT,
    created_at           TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at           TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_doctor_profiles_uuid UNIQUE (uuid),
    CONSTRAINT uq_doctor_profiles_user_id UNIQUE (user_id),
    CONSTRAINT uq_doctor_profiles_license_number UNIQUE (license_number),
    CONSTRAINT fk_doctor_profiles_user_id_users
        FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE,
    CONSTRAINT fk_doctor_profiles_hospital_id_hospital_information
        FOREIGN KEY (hospital_id) REFERENCES hospital_information (id) ON DELETE SET NULL,
    CONSTRAINT ck_doctor_profiles_years_of_experience CHECK (years_of_experience >= 0),
    CONSTRAINT ck_doctor_profiles_consultation_fee CHECK (consultation_fee >= 0)
);
CREATE INDEX ix_doctor_profiles_hospital_id ON doctor_profiles (hospital_id);
CREATE INDEX ix_doctor_profiles_specialization ON doctor_profiles (specialization);
CREATE TRIGGER trg_doctor_profiles_updated_at BEFORE UPDATE ON doctor_profiles
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TABLE patient_profiles (
    id                       BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    uuid                     UUID NOT NULL DEFAULT gen_random_uuid(),
    user_id                  BIGINT NOT NULL,
    date_of_birth            DATE NOT NULL,
    gender                   gender_type NOT NULL,
    phone                    VARCHAR(20),
    address                  TEXT,
    blood_group              blood_group_type NOT NULL DEFAULT 'unknown',
    emergency_contact_name   VARCHAR(150),
    emergency_contact_phone  VARCHAR(20),
    created_at               TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at               TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_patient_profiles_uuid UNIQUE (uuid),
    CONSTRAINT uq_patient_profiles_user_id UNIQUE (user_id),
    CONSTRAINT fk_patient_profiles_user_id_users
        FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE,
    CONSTRAINT ck_patient_profiles_dob_past CHECK (date_of_birth <= CURRENT_DATE)
);
CREATE TRIGGER trg_patient_profiles_updated_at BEFORE UPDATE ON patient_profiles
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

-- =============================================================================
-- SCHEDULING
-- =============================================================================

CREATE TABLE doctor_availability (
    id                    BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    doctor_id             BIGINT NOT NULL,
    day_of_week           SMALLINT NOT NULL,        -- 0 = Monday .. 6 = Sunday
    start_time            TIME NOT NULL,
    end_time              TIME NOT NULL,
    slot_duration_minutes SMALLINT NOT NULL DEFAULT 30,
    is_active             BOOLEAN NOT NULL DEFAULT TRUE,
    created_at            TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at            TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT fk_doctor_availability_doctor_id_doctor_profiles
        FOREIGN KEY (doctor_id) REFERENCES doctor_profiles (id) ON DELETE CASCADE,
    CONSTRAINT uq_doctor_availability_doctor_day_start UNIQUE (doctor_id, day_of_week, start_time),
    CONSTRAINT ck_doctor_availability_day_of_week CHECK (day_of_week BETWEEN 0 AND 6),
    CONSTRAINT ck_doctor_availability_time_range CHECK (end_time > start_time),
    CONSTRAINT ck_doctor_availability_slot_duration CHECK (slot_duration_minutes > 0)
);
CREATE INDEX ix_doctor_availability_doctor_id ON doctor_availability (doctor_id);
CREATE TRIGGER trg_doctor_availability_updated_at BEFORE UPDATE ON doctor_availability
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TABLE appointments (
    id                     BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    uuid                   UUID NOT NULL DEFAULT gen_random_uuid(),
    patient_id             BIGINT NOT NULL,
    doctor_id              BIGINT NOT NULL,
    parent_appointment_id  BIGINT,                       -- set when appointment_type = 'follow_up'
    appointment_type       appointment_type NOT NULL DEFAULT 'regular',
    scheduled_at           TIMESTAMPTZ NOT NULL,
    duration_minutes       SMALLINT NOT NULL DEFAULT 30,
    status                 appointment_status NOT NULL DEFAULT 'pending',
    reason                 VARCHAR(500),
    cancellation_reason    VARCHAR(500),
    created_at             TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at             TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_appointments_uuid UNIQUE (uuid),
    CONSTRAINT fk_appointments_patient_id_patient_profiles
        FOREIGN KEY (patient_id) REFERENCES patient_profiles (id) ON DELETE RESTRICT,
    CONSTRAINT fk_appointments_doctor_id_doctor_profiles
        FOREIGN KEY (doctor_id) REFERENCES doctor_profiles (id) ON DELETE RESTRICT,
    CONSTRAINT fk_appointments_parent_appointment_id_appointments
        FOREIGN KEY (parent_appointment_id) REFERENCES appointments (id) ON DELETE SET NULL,
    CONSTRAINT uq_appointments_doctor_slot UNIQUE (doctor_id, scheduled_at),
    CONSTRAINT ck_appointments_duration CHECK (duration_minutes > 0)
);
CREATE INDEX ix_appointments_patient_id_scheduled_at ON appointments (patient_id, scheduled_at);
CREATE INDEX ix_appointments_doctor_id_scheduled_at ON appointments (doctor_id, scheduled_at);
CREATE INDEX ix_appointments_status ON appointments (status);
CREATE TRIGGER trg_appointments_updated_at BEFORE UPDATE ON appointments
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

-- =============================================================================
-- CLINICAL RECORDS
-- =============================================================================

CREATE TABLE medical_records (
    id               BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    uuid             UUID NOT NULL DEFAULT gen_random_uuid(),
    patient_id       BIGINT NOT NULL,
    doctor_id        BIGINT NOT NULL,
    appointment_id   BIGINT,
    visit_date       TIMESTAMPTZ NOT NULL DEFAULT now(),
    chief_complaint  VARCHAR(500),
    notes            TEXT,
    created_by       BIGINT,
    updated_by       BIGINT,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_medical_records_uuid UNIQUE (uuid),
    CONSTRAINT fk_medical_records_patient_id_patient_profiles
        FOREIGN KEY (patient_id) REFERENCES patient_profiles (id) ON DELETE RESTRICT,
    CONSTRAINT fk_medical_records_doctor_id_doctor_profiles
        FOREIGN KEY (doctor_id) REFERENCES doctor_profiles (id) ON DELETE RESTRICT,
    CONSTRAINT fk_medical_records_appointment_id_appointments
        FOREIGN KEY (appointment_id) REFERENCES appointments (id) ON DELETE SET NULL,
    CONSTRAINT fk_medical_records_created_by_users
        FOREIGN KEY (created_by) REFERENCES users (id) ON DELETE SET NULL,
    CONSTRAINT fk_medical_records_updated_by_users
        FOREIGN KEY (updated_by) REFERENCES users (id) ON DELETE SET NULL
);
CREATE INDEX ix_medical_records_patient_id ON medical_records (patient_id);
CREATE INDEX ix_medical_records_doctor_id ON medical_records (doctor_id);
CREATE INDEX ix_medical_records_appointment_id ON medical_records (appointment_id);
CREATE TRIGGER trg_medical_records_updated_at BEFORE UPDATE ON medical_records
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TABLE diagnoses (
    id                 BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    uuid               UUID NOT NULL DEFAULT gen_random_uuid(),
    medical_record_id  BIGINT NOT NULL,
    diagnosis_code     VARCHAR(20),                 -- ICD-10 code
    diagnosis_name     VARCHAR(255) NOT NULL,
    description        TEXT,
    severity           diagnosis_severity,
    status             diagnosis_status NOT NULL DEFAULT 'active',
    diagnosed_date     DATE NOT NULL DEFAULT CURRENT_DATE,
    created_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_diagnoses_uuid UNIQUE (uuid),
    CONSTRAINT fk_diagnoses_medical_record_id_medical_records
        FOREIGN KEY (medical_record_id) REFERENCES medical_records (id) ON DELETE CASCADE
);
CREATE INDEX ix_diagnoses_medical_record_id ON diagnoses (medical_record_id);
CREATE INDEX ix_diagnoses_diagnosis_code ON diagnoses (diagnosis_code);
CREATE TRIGGER trg_diagnoses_updated_at BEFORE UPDATE ON diagnoses
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TABLE prescriptions (
    id                 BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    uuid               UUID NOT NULL DEFAULT gen_random_uuid(),
    medical_record_id  BIGINT NOT NULL,
    diagnosis_id       BIGINT,
    doctor_id          BIGINT NOT NULL,
    patient_id         BIGINT NOT NULL,
    prescribed_date    DATE NOT NULL DEFAULT CURRENT_DATE,
    notes              TEXT,
    created_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_prescriptions_uuid UNIQUE (uuid),
    CONSTRAINT fk_prescriptions_medical_record_id_medical_records
        FOREIGN KEY (medical_record_id) REFERENCES medical_records (id) ON DELETE CASCADE,
    CONSTRAINT fk_prescriptions_diagnosis_id_diagnoses
        FOREIGN KEY (diagnosis_id) REFERENCES diagnoses (id) ON DELETE SET NULL,
    CONSTRAINT fk_prescriptions_doctor_id_doctor_profiles
        FOREIGN KEY (doctor_id) REFERENCES doctor_profiles (id) ON DELETE RESTRICT,
    CONSTRAINT fk_prescriptions_patient_id_patient_profiles
        FOREIGN KEY (patient_id) REFERENCES patient_profiles (id) ON DELETE RESTRICT
);
CREATE INDEX ix_prescriptions_medical_record_id ON prescriptions (medical_record_id);
CREATE INDEX ix_prescriptions_patient_id ON prescriptions (patient_id);
CREATE TRIGGER trg_prescriptions_updated_at BEFORE UPDATE ON prescriptions
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TABLE prescription_items (
    id               BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    prescription_id  BIGINT NOT NULL,
    medicine_name    VARCHAR(200) NOT NULL,
    dosage           VARCHAR(100) NOT NULL,          -- e.g. "500mg"
    frequency        VARCHAR(100) NOT NULL,          -- e.g. "twice daily"
    route            VARCHAR(50),                    -- oral, IV, topical...
    duration_days    SMALLINT,
    instructions     TEXT,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT fk_prescription_items_prescription_id_prescriptions
        FOREIGN KEY (prescription_id) REFERENCES prescriptions (id) ON DELETE CASCADE,
    CONSTRAINT ck_prescription_items_duration_days CHECK (duration_days > 0)
);
CREATE INDEX ix_prescription_items_prescription_id ON prescription_items (prescription_id);

-- =============================================================================
-- FILES (generic attachment metadata, referenced by reports/history below)
-- =============================================================================

CREATE TABLE files (
    id                  BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    uuid                UUID NOT NULL DEFAULT gen_random_uuid(),
    uploaded_by         BIGINT,
    medical_record_id   BIGINT,
    original_filename   VARCHAR(255) NOT NULL,
    storage_key         VARCHAR(500) NOT NULL,        -- disk path or object-storage key
    storage_backend     storage_backend_type NOT NULL DEFAULT 'local',
    content_type        VARCHAR(100) NOT NULL,
    file_size_bytes     BIGINT NOT NULL,
    checksum_sha256     CHAR(64),
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_files_uuid UNIQUE (uuid),
    CONSTRAINT fk_files_uploaded_by_users
        FOREIGN KEY (uploaded_by) REFERENCES users (id) ON DELETE SET NULL,
    CONSTRAINT fk_files_medical_record_id_medical_records
        FOREIGN KEY (medical_record_id) REFERENCES medical_records (id) ON DELETE SET NULL,
    CONSTRAINT ck_files_file_size_bytes CHECK (file_size_bytes > 0)
);
CREATE INDEX ix_files_medical_record_id ON files (medical_record_id);
CREATE INDEX ix_files_uploaded_by ON files (uploaded_by);

CREATE TABLE medical_reports (
    id                 BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    uuid               UUID NOT NULL DEFAULT gen_random_uuid(),
    patient_id         BIGINT NOT NULL,
    doctor_id          BIGINT,
    medical_record_id  BIGINT,
    file_id            BIGINT,
    report_type        report_type NOT NULL,
    report_name        VARCHAR(255) NOT NULL,
    report_date        DATE NOT NULL,
    summary            TEXT,
    created_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_medical_reports_uuid UNIQUE (uuid),
    CONSTRAINT fk_medical_reports_patient_id_patient_profiles
        FOREIGN KEY (patient_id) REFERENCES patient_profiles (id) ON DELETE RESTRICT,
    CONSTRAINT fk_medical_reports_doctor_id_doctor_profiles
        FOREIGN KEY (doctor_id) REFERENCES doctor_profiles (id) ON DELETE SET NULL,
    CONSTRAINT fk_medical_reports_medical_record_id_medical_records
        FOREIGN KEY (medical_record_id) REFERENCES medical_records (id) ON DELETE SET NULL,
    CONSTRAINT fk_medical_reports_file_id_files
        FOREIGN KEY (file_id) REFERENCES files (id) ON DELETE SET NULL
);
CREATE INDEX ix_medical_reports_patient_id ON medical_reports (patient_id);
CREATE INDEX ix_medical_reports_report_type ON medical_reports (report_type);
CREATE TRIGGER trg_medical_reports_updated_at BEFORE UPDATE ON medical_reports
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TABLE surgery_history (
    id             BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    uuid           UUID NOT NULL DEFAULT gen_random_uuid(),
    patient_id     BIGINT NOT NULL,
    doctor_id      BIGINT,
    file_id        BIGINT,
    surgery_name   VARCHAR(255) NOT NULL,
    surgery_date   DATE NOT NULL,
    hospital_name  VARCHAR(200),
    surgeon_notes  TEXT,
    complications  TEXT,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_surgery_history_uuid UNIQUE (uuid),
    CONSTRAINT fk_surgery_history_patient_id_patient_profiles
        FOREIGN KEY (patient_id) REFERENCES patient_profiles (id) ON DELETE RESTRICT,
    CONSTRAINT fk_surgery_history_doctor_id_doctor_profiles
        FOREIGN KEY (doctor_id) REFERENCES doctor_profiles (id) ON DELETE SET NULL,
    CONSTRAINT fk_surgery_history_file_id_files
        FOREIGN KEY (file_id) REFERENCES files (id) ON DELETE SET NULL
);
CREATE INDEX ix_surgery_history_patient_id ON surgery_history (patient_id);
CREATE TRIGGER trg_surgery_history_updated_at BEFORE UPDATE ON surgery_history
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TABLE health_metrics (
    id           BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    patient_id   BIGINT NOT NULL,
    recorded_by  BIGINT,
    metric_type  metric_type NOT NULL,
    value        NUMERIC(7,2) NOT NULL,
    unit         VARCHAR(20) NOT NULL,
    recorded_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    notes        VARCHAR(255),
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT fk_health_metrics_patient_id_patient_profiles
        FOREIGN KEY (patient_id) REFERENCES patient_profiles (id) ON DELETE RESTRICT,
    CONSTRAINT fk_health_metrics_recorded_by_users
        FOREIGN KEY (recorded_by) REFERENCES users (id) ON DELETE SET NULL
);
CREATE INDEX ix_health_metrics_patient_type_time ON health_metrics (patient_id, metric_type, recorded_at);

-- =============================================================================
-- NOTIFICATIONS & CHATBOT
-- =============================================================================

-- `uuid` was missing from the original design (every other table reachable
-- by its own direct "get/act on this one row" endpoint has one — see
-- DATABASE_DESIGN.md §3's "Tables at a Glance" note). Notifications turned
-- out to need exactly that: `POST /notifications/{notification_uuid}/read`
-- resolves a single notification by its own public id, not through a
-- parent. Added when this gap was found in Module 17 (see the live-DB
-- migration note in DATABASE_DESIGN.md).
CREATE TABLE notifications (
    id                      BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    uuid                    UUID NOT NULL DEFAULT gen_random_uuid(),
    user_id                 BIGINT NOT NULL,
    type                    notification_type NOT NULL,
    title                   VARCHAR(200) NOT NULL,
    message                 TEXT NOT NULL,
    is_read                 BOOLEAN NOT NULL DEFAULT FALSE,
    read_at                 TIMESTAMPTZ,
    related_appointment_id  BIGINT,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_notifications_uuid UNIQUE (uuid),
    CONSTRAINT fk_notifications_user_id_users
        FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE,
    CONSTRAINT fk_notifications_related_appointment_id_appointments
        FOREIGN KEY (related_appointment_id) REFERENCES appointments (id) ON DELETE SET NULL
);
CREATE INDEX ix_notifications_user_id_is_read ON notifications (user_id, is_read, created_at);

CREATE TABLE chat_conversations (
    id               BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    uuid             UUID NOT NULL DEFAULT gen_random_uuid(),
    user_id          BIGINT NOT NULL,
    title            VARCHAR(200),
    started_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_message_at  TIMESTAMPTZ,
    is_active        BOOLEAN NOT NULL DEFAULT TRUE,
    CONSTRAINT uq_chat_conversations_uuid UNIQUE (uuid),
    CONSTRAINT fk_chat_conversations_user_id_users
        FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
);
CREATE INDEX ix_chat_conversations_user_id ON chat_conversations (user_id);

CREATE TABLE chat_messages (
    id               BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    conversation_id  BIGINT NOT NULL,
    sender           chat_sender_type NOT NULL,
    content          TEXT NOT NULL,
    model_name       VARCHAR(100),
    tokens_used      INTEGER,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT fk_chat_messages_conversation_id_chat_conversations
        FOREIGN KEY (conversation_id) REFERENCES chat_conversations (id) ON DELETE CASCADE
);
CREATE INDEX ix_chat_messages_conversation_id_created_at ON chat_messages (conversation_id, created_at);

-- =============================================================================
-- AUDIT & ACTIVITY (append-only)
-- =============================================================================

CREATE TABLE audit_logs (
    id           BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id      BIGINT,
    action       audit_action_type NOT NULL,
    entity_type  VARCHAR(100) NOT NULL,
    entity_id    BIGINT NOT NULL,
    before_data  JSONB,
    after_data   JSONB,
    ip_address   INET,
    user_agent   VARCHAR(500),
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT fk_audit_logs_user_id_users
        FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE SET NULL
);
CREATE INDEX ix_audit_logs_entity_type_entity_id ON audit_logs (entity_type, entity_id);
CREATE INDEX ix_audit_logs_user_id_created_at ON audit_logs (user_id, created_at);
CREATE INDEX ix_audit_logs_created_at ON audit_logs (created_at);

CREATE TABLE user_activity_logs (
    id             BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id        BIGINT,
    activity_type  activity_type NOT NULL,
    ip_address     INET,
    user_agent     VARCHAR(500),
    device_info    VARCHAR(255),
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT fk_user_activity_logs_user_id_users
        FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE SET NULL
);
CREATE INDEX ix_user_activity_logs_user_id_created_at ON user_activity_logs (user_id, created_at);
CREATE INDEX ix_user_activity_logs_activity_type ON user_activity_logs (activity_type);
