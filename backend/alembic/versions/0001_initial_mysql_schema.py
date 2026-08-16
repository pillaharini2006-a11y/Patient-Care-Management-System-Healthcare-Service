"""Initial MySQL schema baseline (PostgreSQL -> MySQL migration).

Replaces migrations 0001-0004 (which targeted PostgreSQL: `Identity()`
columns, `ALTER TYPE ... ADD/RENAME VALUE`, `INET`/`JSONB` types) with a
single fresh baseline generated directly from the current ORM model
metadata (`Base.metadata.sorted_tables`, compiled with SQLAlchemy's MySQL
dialect) rather than hand-porting each historical migration's raw
PostgreSQL DDL statement by statement.

Why squash instead of port:
- No live database has ever existed for this project (PostgreSQL or
  MySQL) — every previous migration was only ever verified via offline
  SQL rendering (`alembic upgrade head --sql`), never applied to a real
  instance. There is no deployment history or production data to
  preserve, so squashing loses nothing a live-migration history would
  have protected.
- Several of the old migrations' raw SQL has *no* MySQL equivalent at
  all: `ALTER TYPE activity_type ADD VALUE` (0003) and
  `ALTER TYPE appointment_status RENAME VALUE`/`ADD VALUE` (0004) are
  PostgreSQL-only syntax — MySQL has no separate named enum type to
  `ALTER`; enum values are inlined per-column (`ENUM(...)`) and are
  simply whatever the current model declares. Hand-translating those into
  a sequence of `ALTER TABLE ... MODIFY COLUMN ... ENUM(...)` statements
  that reconstruct the exact same end state as this baseline would be
  strictly more code and more transcription risk for zero benefit.
- Generating DDL directly from `Base.metadata` (rather than hand-typing
  22 tables' worth of `op.create_table(...)` calls) guarantees the
  migration matches the models exactly — no risk of a transcription typo
  silently diverging from what the ORM actually expects at runtime. Every
  statement below was verified by compiling
  `CreateTable(table).compile(dialect=mysql.dialect())` /
  `CreateIndex(index).compile(...)` for all 22 tables and cross-checking
  there were zero compile errors and zero remaining PostgreSQL-only
  constructs (e.g. `DEFAULT now()`, which is *invalid* MySQL DDL syntax —
  MySQL requires the literal `CURRENT_TIMESTAMP` keyword or a
  fully-parenthesized expression default; this was caught by that
  verification pass and fixed at the model layer — see
  `app/models/mixins.py`'s `TimestampMixin` — not patched only here).

Storage engine: no explicit `ENGINE=InnoDB` clause — InnoDB has been
MySQL's default storage engine since 5.5 (over a decade), and InnoDB is
required for the foreign-key constraints every table below declares,
so an explicit clause would be redundant on any supported target version.

Character set: the application connects with `?charset=utf8mb4` (see
`Settings.DATABASE_URL`); combined with a modern MySQL server's own
`utf8mb4` default (8.0+), no per-table `CHARACTER SET` clause is needed
here either.

Revision ID: 0001
Revises:
Create Date: 2026-07-22
"""

from __future__ import annotations

from typing import Sequence, Union

from alembic import op

revision: str = "0001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create every table + index for the current ORM model set (MySQL)."""
    op.execute(
        """
CREATE TABLE hospital_information (
	name VARCHAR(200) NOT NULL,
	registration_number VARCHAR(100),
	address TEXT NOT NULL,
	city VARCHAR(100),
	phone VARCHAR(20),
	email VARCHAR(255),
	website VARCHAR(255),
	established_date DATE,
	id BIGINT NOT NULL AUTO_INCREMENT,
	uuid CHAR(32) NOT NULL,
	created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
	updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
	CONSTRAINT pk_hospital_information PRIMARY KEY (id),
	CONSTRAINT uq_hospital_information_registration_number UNIQUE (registration_number),
	CONSTRAINT uq_hospital_information_uuid UNIQUE (uuid)
)
        """
    )

    op.execute(
        """
CREATE TABLE users (
	full_name VARCHAR(150) NOT NULL,
	username VARCHAR(50) NOT NULL,
	email VARCHAR(255) NOT NULL,
	hashed_password VARCHAR(255) NOT NULL,
	`role` ENUM('admin','doctor','patient') NOT NULL,
	is_active BOOL NOT NULL,
	last_login_at DATETIME,
	deleted_at DATETIME,
	id BIGINT NOT NULL AUTO_INCREMENT,
	uuid CHAR(32) NOT NULL,
	created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
	updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
	CONSTRAINT pk_users PRIMARY KEY (id),
	CONSTRAINT uq_users_username UNIQUE (username),
	CONSTRAINT uq_users_email UNIQUE (email),
	CONSTRAINT uq_users_uuid UNIQUE (uuid)
)
        """
    )

    op.execute(
        """
CREATE TABLE admin_profiles (
	user_id BIGINT NOT NULL,
	department VARCHAR(100),
	access_level SMALLINT NOT NULL,
	phone VARCHAR(20),
	id BIGINT NOT NULL AUTO_INCREMENT,
	uuid CHAR(32) NOT NULL,
	created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
	updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
	CONSTRAINT pk_admin_profiles PRIMARY KEY (id),
	CONSTRAINT ck_admin_profiles_access_level CHECK (access_level BETWEEN 1 AND 3),
	CONSTRAINT uq_admin_profiles_user_id UNIQUE (user_id),
	CONSTRAINT fk_admin_profiles_user_id_users FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE,
	CONSTRAINT uq_admin_profiles_uuid UNIQUE (uuid)
)
        """
    )

    op.execute(
        """
CREATE TABLE audit_logs (
	user_id BIGINT,
	action ENUM('create','read','update','delete') NOT NULL,
	entity_type VARCHAR(100) NOT NULL,
	entity_id BIGINT NOT NULL,
	before_data JSON,
	after_data JSON,
	ip_address VARCHAR(45),
	user_agent VARCHAR(500),
	created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
	id BIGINT NOT NULL AUTO_INCREMENT,
	CONSTRAINT pk_audit_logs PRIMARY KEY (id),
	CONSTRAINT fk_audit_logs_user_id_users FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE SET NULL
)
        """
    )
    op.execute("CREATE INDEX ix_audit_logs_user_id_created_at ON audit_logs (user_id, created_at)")
    op.execute("CREATE INDEX ix_audit_logs_entity_type_entity_id ON audit_logs (entity_type, entity_id)")
    op.execute("CREATE INDEX ix_audit_logs_created_at ON audit_logs (created_at)")

    op.execute(
        """
CREATE TABLE chat_conversations (
	user_id BIGINT NOT NULL,
	title VARCHAR(200),
	started_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
	last_message_at DATETIME,
	is_active BOOL NOT NULL,
	id BIGINT NOT NULL AUTO_INCREMENT,
	uuid CHAR(32) NOT NULL,
	CONSTRAINT pk_chat_conversations PRIMARY KEY (id),
	CONSTRAINT fk_chat_conversations_user_id_users FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE,
	CONSTRAINT uq_chat_conversations_uuid UNIQUE (uuid)
)
        """
    )
    op.execute("CREATE INDEX ix_chat_conversations_user_id ON chat_conversations (user_id)")

    op.execute(
        """
CREATE TABLE doctor_profiles (
	user_id BIGINT NOT NULL,
	hospital_id BIGINT,
	specialization VARCHAR(100) NOT NULL,
	license_number VARCHAR(50) NOT NULL,
	years_of_experience SMALLINT,
	consultation_fee NUMERIC(10, 2),
	phone VARCHAR(20),
	qualification VARCHAR(255),
	bio TEXT,
	id BIGINT NOT NULL AUTO_INCREMENT,
	uuid CHAR(32) NOT NULL,
	created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
	updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
	CONSTRAINT pk_doctor_profiles PRIMARY KEY (id),
	CONSTRAINT ck_doctor_profiles_years_of_experience CHECK (years_of_experience >= 0),
	CONSTRAINT ck_doctor_profiles_consultation_fee CHECK (consultation_fee >= 0),
	CONSTRAINT uq_doctor_profiles_user_id UNIQUE (user_id),
	CONSTRAINT fk_doctor_profiles_user_id_users FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE,
	CONSTRAINT fk_doctor_profiles_hospital_id_hospital_information FOREIGN KEY(hospital_id) REFERENCES hospital_information (id) ON DELETE SET NULL,
	CONSTRAINT uq_doctor_profiles_license_number UNIQUE (license_number),
	CONSTRAINT uq_doctor_profiles_uuid UNIQUE (uuid)
)
        """
    )
    op.execute("CREATE INDEX ix_doctor_profiles_specialization ON doctor_profiles (specialization)")
    op.execute("CREATE INDEX ix_doctor_profiles_hospital_id ON doctor_profiles (hospital_id)")

    op.execute(
        """
CREATE TABLE password_reset_tokens (
	user_id BIGINT NOT NULL,
	token_hash VARCHAR(255) NOT NULL,
	expires_at DATETIME NOT NULL,
	used_at DATETIME,
	created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
	id BIGINT NOT NULL AUTO_INCREMENT,
	CONSTRAINT pk_password_reset_tokens PRIMARY KEY (id),
	CONSTRAINT fk_password_reset_tokens_user_id_users FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE,
	CONSTRAINT uq_password_reset_tokens_token_hash UNIQUE (token_hash)
)
        """
    )
    op.execute("CREATE INDEX ix_password_reset_tokens_user_id ON password_reset_tokens (user_id)")

    op.execute(
        """
CREATE TABLE patient_profiles (
	user_id BIGINT NOT NULL,
	date_of_birth DATE NOT NULL,
	gender ENUM('male','female','other','prefer_not_to_say') NOT NULL,
	phone VARCHAR(20),
	address TEXT,
	blood_group ENUM('A+','A-','B+','B-','AB+','AB-','O+','O-','unknown') NOT NULL,
	emergency_contact_name VARCHAR(150),
	emergency_contact_phone VARCHAR(20),
	id BIGINT NOT NULL AUTO_INCREMENT,
	uuid CHAR(32) NOT NULL,
	created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
	updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
	CONSTRAINT pk_patient_profiles PRIMARY KEY (id),
	CONSTRAINT uq_patient_profiles_user_id UNIQUE (user_id),
	CONSTRAINT fk_patient_profiles_user_id_users FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE,
	CONSTRAINT uq_patient_profiles_uuid UNIQUE (uuid)
)
        """
    )

    op.execute(
        """
CREATE TABLE refresh_tokens (
	user_id BIGINT NOT NULL,
	token_hash VARCHAR(255) NOT NULL,
	issued_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
	expires_at DATETIME NOT NULL,
	revoked_at DATETIME,
	replaced_by_token_id BIGINT,
	remember_me BOOL NOT NULL,
	ip_address VARCHAR(45),
	user_agent VARCHAR(500),
	id BIGINT NOT NULL AUTO_INCREMENT,
	CONSTRAINT pk_refresh_tokens PRIMARY KEY (id),
	CONSTRAINT fk_refresh_tokens_user_id_users FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE,
	CONSTRAINT uq_refresh_tokens_token_hash UNIQUE (token_hash),
	CONSTRAINT fk_refresh_tokens_replaced_by_token_id_refresh_tokens FOREIGN KEY(replaced_by_token_id) REFERENCES refresh_tokens (id) ON DELETE SET NULL
)
        """
    )
    op.execute("CREATE INDEX ix_refresh_tokens_user_id ON refresh_tokens (user_id)")
    op.execute("CREATE INDEX ix_refresh_tokens_expires_at ON refresh_tokens (expires_at)")

    op.execute(
        """
CREATE TABLE user_activity_logs (
	user_id BIGINT,
	activity_type ENUM('login_success','login_failed','logout','password_change','password_reset_request','profile_update','account_locked','account_deactivated','account_reactivated') NOT NULL,
	ip_address VARCHAR(45),
	user_agent VARCHAR(500),
	device_info VARCHAR(255),
	created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
	id BIGINT NOT NULL AUTO_INCREMENT,
	CONSTRAINT pk_user_activity_logs PRIMARY KEY (id),
	CONSTRAINT fk_user_activity_logs_user_id_users FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE SET NULL
)
        """
    )
    op.execute("CREATE INDEX ix_user_activity_logs_activity_type ON user_activity_logs (activity_type)")
    op.execute("CREATE INDEX ix_user_activity_logs_user_id_created_at ON user_activity_logs (user_id, created_at)")

    op.execute(
        """
CREATE TABLE appointments (
	patient_id BIGINT NOT NULL,
	doctor_id BIGINT NOT NULL,
	parent_appointment_id BIGINT,
	appointment_type ENUM('regular','follow_up') NOT NULL,
	scheduled_at DATETIME NOT NULL,
	duration_minutes SMALLINT NOT NULL,
	status ENUM('scheduled','confirmed','checked_in','completed','cancelled','no_show','rescheduled') NOT NULL,
	reason VARCHAR(500),
	cancellation_reason VARCHAR(500),
	consultation_notes TEXT,
	id BIGINT NOT NULL AUTO_INCREMENT,
	uuid CHAR(32) NOT NULL,
	created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
	updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
	CONSTRAINT pk_appointments PRIMARY KEY (id),
	CONSTRAINT uq_appointments_doctor_id_scheduled_at UNIQUE (doctor_id, scheduled_at),
	CONSTRAINT ck_appointments_duration CHECK (duration_minutes > 0),
	CONSTRAINT fk_appointments_patient_id_patient_profiles FOREIGN KEY(patient_id) REFERENCES patient_profiles (id) ON DELETE RESTRICT,
	CONSTRAINT fk_appointments_doctor_id_doctor_profiles FOREIGN KEY(doctor_id) REFERENCES doctor_profiles (id) ON DELETE RESTRICT,
	CONSTRAINT fk_appointments_parent_appointment_id_appointments FOREIGN KEY(parent_appointment_id) REFERENCES appointments (id) ON DELETE SET NULL,
	CONSTRAINT uq_appointments_uuid UNIQUE (uuid)
)
        """
    )
    op.execute("CREATE INDEX ix_appointments_patient_id ON appointments (patient_id)")
    op.execute("CREATE INDEX ix_appointments_doctor_id ON appointments (doctor_id)")

    op.execute(
        """
CREATE TABLE chat_messages (
	conversation_id BIGINT NOT NULL,
	sender ENUM('user','assistant','system') NOT NULL,
	content TEXT NOT NULL,
	model_name VARCHAR(100),
	tokens_used INTEGER,
	created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
	id BIGINT NOT NULL AUTO_INCREMENT,
	CONSTRAINT pk_chat_messages PRIMARY KEY (id),
	CONSTRAINT fk_chat_messages_conversation_id_chat_conversations FOREIGN KEY(conversation_id) REFERENCES chat_conversations (id) ON DELETE CASCADE
)
        """
    )
    op.execute("CREATE INDEX ix_chat_messages_conversation_id_created_at ON chat_messages (conversation_id, created_at)")

    op.execute(
        """
CREATE TABLE doctor_availability (
	doctor_id BIGINT NOT NULL,
	day_of_week SMALLINT NOT NULL,
	start_time TIME NOT NULL,
	end_time TIME NOT NULL,
	slot_duration_minutes SMALLINT NOT NULL,
	is_active BOOL NOT NULL,
	id BIGINT NOT NULL AUTO_INCREMENT,
	created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
	updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
	CONSTRAINT pk_doctor_availability PRIMARY KEY (id),
	CONSTRAINT uq_doctor_availability_doctor_id_day_of_week_start_time UNIQUE (doctor_id, day_of_week, start_time),
	CONSTRAINT ck_doctor_availability_day_of_week CHECK (day_of_week BETWEEN 0 AND 6),
	CONSTRAINT ck_doctor_availability_time_range CHECK (end_time > start_time),
	CONSTRAINT ck_doctor_availability_slot_duration CHECK (slot_duration_minutes > 0),
	CONSTRAINT fk_doctor_availability_doctor_id_doctor_profiles FOREIGN KEY(doctor_id) REFERENCES doctor_profiles (id) ON DELETE CASCADE
)
        """
    )
    op.execute("CREATE INDEX ix_doctor_availability_doctor_id ON doctor_availability (doctor_id)")

    op.execute(
        """
CREATE TABLE health_metrics (
	patient_id BIGINT NOT NULL,
	recorded_by BIGINT,
	metric_type ENUM('blood_pressure_systolic','blood_pressure_diastolic','heart_rate','respiratory_rate','body_temperature','spo2','weight','height','bmi','blood_glucose') NOT NULL,
	value NUMERIC(7, 2) NOT NULL,
	unit VARCHAR(20) NOT NULL,
	recorded_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
	notes VARCHAR(255),
	created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
	id BIGINT NOT NULL AUTO_INCREMENT,
	CONSTRAINT pk_health_metrics PRIMARY KEY (id),
	CONSTRAINT fk_health_metrics_patient_id_patient_profiles FOREIGN KEY(patient_id) REFERENCES patient_profiles (id) ON DELETE RESTRICT,
	CONSTRAINT fk_health_metrics_recorded_by_users FOREIGN KEY(recorded_by) REFERENCES users (id) ON DELETE SET NULL
)
        """
    )
    op.execute("CREATE INDEX ix_health_metrics_patient_type_time ON health_metrics (patient_id, metric_type, recorded_at)")

    op.execute(
        """
CREATE TABLE medical_records (
	patient_id BIGINT NOT NULL,
	doctor_id BIGINT NOT NULL,
	appointment_id BIGINT,
	visit_date DATETIME NOT NULL,
	chief_complaint VARCHAR(500),
	notes TEXT,
	created_by BIGINT,
	updated_by BIGINT,
	id BIGINT NOT NULL AUTO_INCREMENT,
	uuid CHAR(32) NOT NULL,
	created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
	updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
	CONSTRAINT pk_medical_records PRIMARY KEY (id),
	CONSTRAINT fk_medical_records_patient_id_patient_profiles FOREIGN KEY(patient_id) REFERENCES patient_profiles (id) ON DELETE RESTRICT,
	CONSTRAINT fk_medical_records_doctor_id_doctor_profiles FOREIGN KEY(doctor_id) REFERENCES doctor_profiles (id) ON DELETE RESTRICT,
	CONSTRAINT fk_medical_records_appointment_id_appointments FOREIGN KEY(appointment_id) REFERENCES appointments (id) ON DELETE SET NULL,
	CONSTRAINT fk_medical_records_created_by_users FOREIGN KEY(created_by) REFERENCES users (id) ON DELETE SET NULL,
	CONSTRAINT fk_medical_records_updated_by_users FOREIGN KEY(updated_by) REFERENCES users (id) ON DELETE SET NULL,
	CONSTRAINT uq_medical_records_uuid UNIQUE (uuid)
)
        """
    )
    op.execute("CREATE INDEX ix_medical_records_appointment_id ON medical_records (appointment_id)")
    op.execute("CREATE INDEX ix_medical_records_patient_id ON medical_records (patient_id)")
    op.execute("CREATE INDEX ix_medical_records_doctor_id ON medical_records (doctor_id)")

    op.execute(
        """
CREATE TABLE notifications (
	user_id BIGINT NOT NULL,
	type ENUM('appointment_reminder','appointment_confirmed','appointment_cancelled','appointment_rescheduled','new_prescription','new_medical_record','new_message','system_alert') NOT NULL,
	title VARCHAR(200) NOT NULL,
	message TEXT NOT NULL,
	is_read BOOL NOT NULL,
	read_at DATETIME,
	related_appointment_id BIGINT,
	created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
	id BIGINT NOT NULL AUTO_INCREMENT,
	uuid CHAR(32) NOT NULL,
	CONSTRAINT pk_notifications PRIMARY KEY (id),
	CONSTRAINT fk_notifications_user_id_users FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE,
	CONSTRAINT fk_notifications_related_appointment_id_appointments FOREIGN KEY(related_appointment_id) REFERENCES appointments (id) ON DELETE SET NULL,
	CONSTRAINT uq_notifications_uuid UNIQUE (uuid)
)
        """
    )
    op.execute("CREATE INDEX ix_notifications_user_id_is_read ON notifications (user_id, is_read, created_at)")

    op.execute(
        """
CREATE TABLE diagnoses (
	medical_record_id BIGINT NOT NULL,
	diagnosis_code VARCHAR(20),
	diagnosis_name VARCHAR(255) NOT NULL,
	description TEXT,
	severity ENUM('mild','moderate','severe','critical'),
	status ENUM('active','resolved','chronic','ruled_out') NOT NULL,
	diagnosed_date DATE NOT NULL,
	id BIGINT NOT NULL AUTO_INCREMENT,
	uuid CHAR(32) NOT NULL,
	created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
	updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
	CONSTRAINT pk_diagnoses PRIMARY KEY (id),
	CONSTRAINT fk_diagnoses_medical_record_id_medical_records FOREIGN KEY(medical_record_id) REFERENCES medical_records (id) ON DELETE CASCADE,
	CONSTRAINT uq_diagnoses_uuid UNIQUE (uuid)
)
        """
    )
    op.execute("CREATE INDEX ix_diagnoses_diagnosis_code ON diagnoses (diagnosis_code)")
    op.execute("CREATE INDEX ix_diagnoses_medical_record_id ON diagnoses (medical_record_id)")

    op.execute(
        """
CREATE TABLE files (
	uploaded_by BIGINT,
	medical_record_id BIGINT,
	original_filename VARCHAR(255) NOT NULL,
	storage_key VARCHAR(500) NOT NULL,
	storage_backend ENUM('local','s3','azure_blob') NOT NULL,
	content_type VARCHAR(100) NOT NULL,
	file_size_bytes BIGINT NOT NULL,
	checksum_sha256 VARCHAR(64),
	created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
	id BIGINT NOT NULL AUTO_INCREMENT,
	uuid CHAR(32) NOT NULL,
	CONSTRAINT pk_files PRIMARY KEY (id),
	CONSTRAINT ck_files_file_size_bytes CHECK (file_size_bytes > 0),
	CONSTRAINT fk_files_uploaded_by_users FOREIGN KEY(uploaded_by) REFERENCES users (id) ON DELETE SET NULL,
	CONSTRAINT fk_files_medical_record_id_medical_records FOREIGN KEY(medical_record_id) REFERENCES medical_records (id) ON DELETE SET NULL,
	CONSTRAINT uq_files_uuid UNIQUE (uuid)
)
        """
    )
    op.execute("CREATE INDEX ix_files_uploaded_by ON files (uploaded_by)")
    op.execute("CREATE INDEX ix_files_medical_record_id ON files (medical_record_id)")

    op.execute(
        """
CREATE TABLE medical_reports (
	patient_id BIGINT NOT NULL,
	doctor_id BIGINT,
	medical_record_id BIGINT,
	file_id BIGINT,
	report_type ENUM('lab','radiology','pathology','cardiology','other') NOT NULL,
	report_name VARCHAR(255) NOT NULL,
	report_date DATE NOT NULL,
	summary TEXT,
	id BIGINT NOT NULL AUTO_INCREMENT,
	uuid CHAR(32) NOT NULL,
	created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
	updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
	CONSTRAINT pk_medical_reports PRIMARY KEY (id),
	CONSTRAINT fk_medical_reports_patient_id_patient_profiles FOREIGN KEY(patient_id) REFERENCES patient_profiles (id) ON DELETE RESTRICT,
	CONSTRAINT fk_medical_reports_doctor_id_doctor_profiles FOREIGN KEY(doctor_id) REFERENCES doctor_profiles (id) ON DELETE SET NULL,
	CONSTRAINT fk_medical_reports_medical_record_id_medical_records FOREIGN KEY(medical_record_id) REFERENCES medical_records (id) ON DELETE SET NULL,
	CONSTRAINT fk_medical_reports_file_id_files FOREIGN KEY(file_id) REFERENCES files (id) ON DELETE SET NULL,
	CONSTRAINT uq_medical_reports_uuid UNIQUE (uuid)
)
        """
    )
    op.execute("CREATE INDEX ix_medical_reports_patient_id ON medical_reports (patient_id)")
    op.execute("CREATE INDEX ix_medical_reports_report_type ON medical_reports (report_type)")

    op.execute(
        """
CREATE TABLE prescriptions (
	medical_record_id BIGINT NOT NULL,
	diagnosis_id BIGINT,
	doctor_id BIGINT NOT NULL,
	patient_id BIGINT NOT NULL,
	prescribed_date DATE NOT NULL,
	notes TEXT,
	id BIGINT NOT NULL AUTO_INCREMENT,
	uuid CHAR(32) NOT NULL,
	created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
	updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
	CONSTRAINT pk_prescriptions PRIMARY KEY (id),
	CONSTRAINT fk_prescriptions_medical_record_id_medical_records FOREIGN KEY(medical_record_id) REFERENCES medical_records (id) ON DELETE CASCADE,
	CONSTRAINT fk_prescriptions_diagnosis_id_diagnoses FOREIGN KEY(diagnosis_id) REFERENCES diagnoses (id) ON DELETE SET NULL,
	CONSTRAINT fk_prescriptions_doctor_id_doctor_profiles FOREIGN KEY(doctor_id) REFERENCES doctor_profiles (id) ON DELETE RESTRICT,
	CONSTRAINT fk_prescriptions_patient_id_patient_profiles FOREIGN KEY(patient_id) REFERENCES patient_profiles (id) ON DELETE RESTRICT,
	CONSTRAINT uq_prescriptions_uuid UNIQUE (uuid)
)
        """
    )
    op.execute("CREATE INDEX ix_prescriptions_medical_record_id ON prescriptions (medical_record_id)")
    op.execute("CREATE INDEX ix_prescriptions_patient_id ON prescriptions (patient_id)")

    op.execute(
        """
CREATE TABLE surgery_history (
	patient_id BIGINT NOT NULL,
	doctor_id BIGINT,
	file_id BIGINT,
	surgery_name VARCHAR(255) NOT NULL,
	surgery_date DATE NOT NULL,
	hospital_name VARCHAR(200),
	surgeon_notes TEXT,
	complications TEXT,
	id BIGINT NOT NULL AUTO_INCREMENT,
	uuid CHAR(32) NOT NULL,
	created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
	updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
	CONSTRAINT pk_surgery_history PRIMARY KEY (id),
	CONSTRAINT fk_surgery_history_patient_id_patient_profiles FOREIGN KEY(patient_id) REFERENCES patient_profiles (id) ON DELETE RESTRICT,
	CONSTRAINT fk_surgery_history_doctor_id_doctor_profiles FOREIGN KEY(doctor_id) REFERENCES doctor_profiles (id) ON DELETE SET NULL,
	CONSTRAINT fk_surgery_history_file_id_files FOREIGN KEY(file_id) REFERENCES files (id) ON DELETE SET NULL,
	CONSTRAINT uq_surgery_history_uuid UNIQUE (uuid)
)
        """
    )
    op.execute("CREATE INDEX ix_surgery_history_patient_id ON surgery_history (patient_id)")

    op.execute(
        """
CREATE TABLE prescription_items (
	prescription_id BIGINT NOT NULL,
	medicine_name VARCHAR(200) NOT NULL,
	dosage VARCHAR(100) NOT NULL,
	frequency VARCHAR(100) NOT NULL,
	route VARCHAR(50),
	duration_days SMALLINT,
	instructions TEXT,
	created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
	id BIGINT NOT NULL AUTO_INCREMENT,
	CONSTRAINT pk_prescription_items PRIMARY KEY (id),
	CONSTRAINT ck_prescription_items_duration_days CHECK (duration_days > 0),
	CONSTRAINT fk_prescription_items_prescription_id_prescriptions FOREIGN KEY(prescription_id) REFERENCES prescriptions (id) ON DELETE CASCADE
)
        """
    )
    op.execute("CREATE INDEX ix_prescription_items_prescription_id ON prescription_items (prescription_id)")


def downgrade() -> None:
    """Drop every table, in reverse FK-dependency order."""
    op.execute("DROP TABLE IF EXISTS prescription_items")
    op.execute("DROP TABLE IF EXISTS surgery_history")
    op.execute("DROP TABLE IF EXISTS prescriptions")
    op.execute("DROP TABLE IF EXISTS medical_reports")
    op.execute("DROP TABLE IF EXISTS files")
    op.execute("DROP TABLE IF EXISTS diagnoses")
    op.execute("DROP TABLE IF EXISTS notifications")
    op.execute("DROP TABLE IF EXISTS medical_records")
    op.execute("DROP TABLE IF EXISTS health_metrics")
    op.execute("DROP TABLE IF EXISTS doctor_availability")
    op.execute("DROP TABLE IF EXISTS chat_messages")
    op.execute("DROP TABLE IF EXISTS appointments")
    op.execute("DROP TABLE IF EXISTS user_activity_logs")
    op.execute("DROP TABLE IF EXISTS refresh_tokens")
    op.execute("DROP TABLE IF EXISTS patient_profiles")
    op.execute("DROP TABLE IF EXISTS password_reset_tokens")
    op.execute("DROP TABLE IF EXISTS doctor_profiles")
    op.execute("DROP TABLE IF EXISTS chat_conversations")
    op.execute("DROP TABLE IF EXISTS audit_logs")
    op.execute("DROP TABLE IF EXISTS admin_profiles")
    op.execute("DROP TABLE IF EXISTS users")
    op.execute("DROP TABLE IF EXISTS hospital_information")
