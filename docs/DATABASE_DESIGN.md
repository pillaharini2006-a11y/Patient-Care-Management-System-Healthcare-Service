# Patient Care Management System — Database Design

**Scope:** database design only (schema, ER model, SQLAlchemy models). No API/service code.
**Engine:** MySQL (migrated from PostgreSQL at Module 11 — see **§15** for the full migration record; treat any PostgreSQL-specific syntax in §§1–14 below as historical design rationale, not the applied schema).
**Companion files:**
- [`backend/app/db/schema.sql`](../backend/app/db/schema.sql) — the *original* PostgreSQL-era raw DDL reference (20 tables). Superseded by the Alembic migrations as the source of truth for the applied schema since Module 6 (extension tables were never back-ported into it) and now historical-only post-MySQL-migration — see its own header comment and §15.
- [`backend/app/db/base.py`](../backend/app/db/base.py) — declarative base + Alembic naming convention
- [`backend/app/models/*.py`](../backend/app/models/) — SQLAlchemy 2.0 ORM models, the actual current source of truth for the schema; applied via `backend/alembic/versions/0001_initial_mysql_schema.py`

Both were validated: the DDL was cross-checked statement by statement via SQLAlchemy's dialect-specific DDL compiler (no local database server has been available in this environment at any point in this project to run it live — see §12 and §15.4), and every ORM model was actually imported with SQLAlchemy 2.0.35 to confirm all 22 tables and relationships resolve without error.

---

## 1. Entity-Relationship Diagram

```mermaid
erDiagram
    USERS ||--o| ADMIN_PROFILES : "1:1"
    USERS ||--o| DOCTOR_PROFILES : "1:1"
    USERS ||--o| PATIENT_PROFILES : "1:1"
    HOSPITAL_INFORMATION ||--o{ DOCTOR_PROFILES : employs
    DOCTOR_PROFILES ||--o{ DOCTOR_AVAILABILITY : defines
    PATIENT_PROFILES ||--o{ APPOINTMENTS : books
    DOCTOR_PROFILES ||--o{ APPOINTMENTS : accepts
    APPOINTMENTS |o--o{ APPOINTMENTS : "follow_up of (self-FK)"
    PATIENT_PROFILES ||--o{ MEDICAL_RECORDS : "has history"
    DOCTOR_PROFILES ||--o{ MEDICAL_RECORDS : authors
    APPOINTMENTS |o--o{ MEDICAL_RECORDS : "produced during"
    MEDICAL_RECORDS ||--o{ DIAGNOSES : contains
    MEDICAL_RECORDS ||--o{ PRESCRIPTIONS : contains
    DIAGNOSES |o--o{ PRESCRIPTIONS : treats
    PRESCRIPTIONS ||--o{ PRESCRIPTION_ITEMS : lists
    PATIENT_PROFILES ||--o{ MEDICAL_REPORTS : has
    DOCTOR_PROFILES |o--o{ MEDICAL_REPORTS : orders
    MEDICAL_RECORDS |o--o{ MEDICAL_REPORTS : includes
    PATIENT_PROFILES ||--o{ SURGERY_HISTORY : has
    PATIENT_PROFILES ||--o{ HEALTH_METRICS : has
    USERS |o--o{ FILES : uploads
    MEDICAL_RECORDS |o--o{ FILES : attaches
    FILES |o--o| MEDICAL_REPORTS : backs
    FILES |o--o| SURGERY_HISTORY : backs
    USERS ||--o{ NOTIFICATIONS : receives
    APPOINTMENTS |o--o{ NOTIFICATIONS : triggers
    USERS ||--o{ CHAT_CONVERSATIONS : starts
    CHAT_CONVERSATIONS ||--o{ CHAT_MESSAGES : contains
    USERS |o--o{ AUDIT_LOGS : "acted by (nullable)"
    USERS |o--o{ USER_ACTIVITY_LOGS : "acted by (nullable)"
```

Notation: `||` = exactly one, `o|` = zero-or-one, `o{` = zero-or-many.

---

## 2. Normalization

All tables are in **3NF**; a few deliberate, documented departures trade strict normalization for query practicality (common in OLTP clinical schemas). Rationale for each non-obvious decision:

| Decision | Why |
|---|---|
| **`admin_profiles` / `doctor_profiles` / `patient_profiles` split from `users`** (table-per-subtype) | Role-specific required columns (e.g. `date_of_birth` for patients, `license_number` for doctors) would otherwise be nullable on `users` for two-thirds of rows — a classic 3NF violation (non-key columns depending on "which role", not the whole key). Splitting keeps each table's NOT NULL constraints meaningful. |
| **`prescription_items` split from `prescriptions`** | A prescription can list multiple medicines. Storing them as one delimited text column would violate 1NF (repeating groups). A header/line-item pattern (like `orders`/`order_items`) is the standard normalized shape. |
| **`health_metrics` as type+value+unit rows, not one column per vital sign** | Modeling `blood_pressure`, `heart_rate`, `weight`, `spo2`, etc. as separate columns on one row produces a wide, mostly-NULL table and requires a migration every time a new vital is tracked. A narrow `(metric_type, value, unit, recorded_at)` table is the standard time-series pattern for vitals and stays additive. Trade-off: `value` isn't strongly typed per metric — acceptable because vitals are always numeric, and unit is stored alongside for correct interpretation. |
| **`files` as a shared table with nullable FKs from `medical_reports`/`surgery_history`/`medical_records`**, rather than duplicating filename/size/checksum/storage columns on each | Avoids repeating the same attribute group (a transitive dependency on "the file", not on the owning record) across three tables — classic 3NF reasoning. A single `files` table is also where storage-backend migration (local → S3) and antivirus/scan status (see `ARCHITECTURE.md` §8) get maintained once instead of three times. |
| **Follow-up appointments modeled as `appointments.parent_appointment_id` (self-FK) + `appointment_type`, not a separate `follow_up_appointments` table** | A follow-up *is* an appointment — it needs the same doctor/patient/time/status columns. A separate table would duplicate every column from `appointments` (a 3NF transitive-dependency violation) just to add one relationship. A self-referencing FK captures "this appointment follows that one" without duplicating structure. |
| **`audit_logs` vs `user_activity_logs` kept as two tables, not one** | Different purpose, retention policy, and query pattern: `audit_logs` is the PHI/data-mutation trail required for compliance (`ARCHITECTURE.md` §9) queried by `(entity_type, entity_id)`; `user_activity_logs` is auth/session security telemetry (logins, lockouts) queried by `(user_id, created_at)`. Merging them would force a wide, mostly-NULL row shape and mix retention requirements. |
| **`before_data`/`after_data` as `JSONB` on `audit_logs`** | The set of columns that change varies per entity type (a diagnosis edit vs. a profile edit). A fixed relational shape would need one nullable column per possible field across every auditable table. JSONB keeps the audit row schema-stable while still being queryable (`@>`, `->>`) and indexable (GIN) if needed later. |

**Surrogate keys:** every table uses a `BIGINT GENERATED ALWAYS AS IDENTITY` internal primary key (`id`) for fast joins/indexes, plus a `UUID` (`uuid`, unique, indexed) on entity tables that are ever returned to a client or used in a URL. This directly addresses the concern raised in `ARCHITECTURE.md` §5/§14 — "RBAC alone doesn't stop a doctor from requesting another doctor's patient by ID" — by making the externally-visible identifier non-sequential and non-enumerable, on top of (not instead of) the service-layer ownership check.

---

## 3. Tables at a Glance

| Table | Purpose | Primary Key | Key Foreign Keys |
|---|---|---|---|
| `users` | Login identity for all roles | `id` (+`uuid`) | — |
| `admin_profiles` | Admin-specific attributes | `id` (+`uuid`) | `user_id` → users |
| `doctor_profiles` | Doctor-specific attributes | `id` (+`uuid`) | `user_id` → users, `hospital_id` → hospital_information |
| `patient_profiles` | Patient-specific attributes | `id` (+`uuid`) | `user_id` → users |
| `hospital_information` | Facility/branch metadata | `id` (+`uuid`) | — |
| `doctor_availability` | Recurring weekly open slots | `id` | `doctor_id` → doctor_profiles |
| `appointments` | Scheduled visits (incl. follow-ups) | `id` (+`uuid`) | `patient_id`, `doctor_id`, `parent_appointment_id` (self) |
| `medical_records` | One row per clinical encounter | `id` (+`uuid`) | `patient_id`, `doctor_id`, `appointment_id`, `created_by`/`updated_by` → users |
| `diagnoses` | Diagnoses tied to a visit | `id` (+`uuid`) | `medical_record_id` |
| `prescriptions` | Prescription header | `id` (+`uuid`) | `medical_record_id`, `diagnosis_id`, `doctor_id`, `patient_id` |
| `prescription_items` | Individual medicines on a prescription | `id` | `prescription_id` |
| `medical_reports` | Lab/radiology/pathology reports | `id` (+`uuid`) | `patient_id`, `doctor_id`, `medical_record_id`, `file_id` |
| `surgery_history` | Past surgical procedures | `id` (+`uuid`) | `patient_id`, `doctor_id`, `file_id` |
| `health_metrics` | Vitals time series | `id` | `patient_id`, `recorded_by` → users |
| `files` | Uploaded file metadata | `id` (+`uuid`) | `uploaded_by` → users, `medical_record_id` |
| `notifications` | In-app notifications | `id` (+`uuid`) | `user_id`, `related_appointment_id` |
| `chat_conversations` | AI assistant conversation threads | `id` (+`uuid`) | `user_id` |
| `chat_messages` | Individual chat turns | `id` | `conversation_id` |
| `audit_logs` | Append-only PHI access/mutation trail | `id` | `user_id` (nullable) |
| `user_activity_logs` | Append-only auth/session events | `id` | `user_id` (nullable) |

Full column definitions, types, and constraints: see [`schema.sql`](../backend/app/db/schema.sql).

---

## 4. Primary Keys & Foreign Keys

> **Engine note**: this section describes the original PostgreSQL-era design. The project migrated to MySQL after Module 10 — **§15 (MySQL Migration Notes)** documents exactly what changed at the type/DDL level and supersedes any PostgreSQL-specific claim below (`GENERATED ALWAYS AS IDENTITY`, native `UUID`, `INET`, `JSONB`). The *design intent* on this page (why a surrogate PK, why UUIDs are public-facing, why `ON DELETE` policy is per-relationship) is unchanged — only the storage-engine-specific syntax is.

- **PK pattern** (PostgreSQL-era; see §15 for the MySQL equivalent): `id BIGINT GENERATED ALWAYS AS IDENTITY` everywhere — `IDENTITY` (SQL-standard) rather than legacy `SERIAL`, per then-current Postgres best practice.
- **Public ID pattern**: entity tables also carry `uuid UUID UNIQUE DEFAULT gen_random_uuid()` for anything exposed through the API. Internal joins always use `id`, never `uuid` (UUID FKs are slower to index and to join on at scale).
- **`ON DELETE` policy is deliberate per relationship**, matching `ARCHITECTURE.md` §6 ("never cascade-delete clinical history"):
  - `CASCADE` — only for true ownership/subtype relationships where the child is meaningless without the parent and carries no independent record-keeping value: `admin_profiles/doctor_profiles/patient_profiles → users`, `prescription_items → prescriptions`, `diagnoses → medical_records`, `prescriptions → medical_records`, `chat_messages → chat_conversations`, `notifications → users`, `doctor_availability → doctor_profiles`.
  - `RESTRICT` — for anything referencing a patient or doctor from a clinical record, so a profile can never be hard-deleted while history exists: `appointments`, `medical_records`, `prescriptions`, `medical_reports`, `surgery_history`, `health_metrics` all `RESTRICT` on `patient_id`/`doctor_id`. Users are deactivated (`is_active=false`, `deleted_at`), never hard-deleted, once they have clinical history — see §5.
  - `SET NULL` — for optional, non-defining links where losing the reference shouldn't block or cascade a delete: `appointments.parent_appointment_id`, `medical_records.appointment_id`, `prescriptions.diagnosis_id`, file links (`medical_reports.file_id`, `surgery_history.file_id`, `files.medical_record_id`), `created_by`/`updated_by`/`uploaded_by`/`recorded_by`/`audit_logs.user_id`/`user_activity_logs.user_id` (audit/activity rows must survive user deletion for compliance).

---

## 5. Indexes

Every foreign key has a supporting index. (Historical note: this was written when the target was PostgreSQL, which does **not** auto-index FK columns — a common oversight worth calling out explicitly there. MySQL's InnoDB *does* auto-create an index on every FK column, so on the current MySQL target this is belt-and-suspenders rather than filling a gap — kept anyway since it costs nothing and documents intent explicitly rather than relying on an engine-specific implicit behavior.) Additional composite/lookup indexes, chosen for the query patterns the app actually needs:

| Index | Table | Why |
|---|---|---|
| `uq_users_username`, `uq_users_email` | `users` | Login lookups; also enforce uniqueness |
| `ix_users_role` | `users` | Admin dashboards filter/list by role |
| `ix_doctor_profiles_specialization` | `doctor_profiles` | Patient-facing "find a doctor" search |
| `ix_appointments_doctor_id_scheduled_at`, `ix_appointments_patient_id_scheduled_at` | `appointments` | Calendar views for a given doctor/patient over a date range — the two hottest queries in the system |
| `uq_appointments_doctor_slot` (unique on `doctor_id, scheduled_at`) | `appointments` | Prevents exact double-booking at the DB layer, not just in the service layer |
| `ix_medical_records_patient_id`, `ix_medical_records_doctor_id` | `medical_records` | Patient history view; doctor's patient list |
| `ix_health_metrics_patient_type_time` (composite: `patient_id, metric_type, recorded_at`) | `health_metrics` | Vitals trend charts always filter by patient + metric type, sorted by time |
| `ix_notifications_user_id_is_read` (composite: `user_id, is_read, created_at`) | `notifications` | Unread-notification bell/badge query, most frequent read pattern |
| `ix_audit_logs_entity_type_entity_id` | `audit_logs` | "Who accessed this record" compliance lookups |
| `ix_audit_logs_user_id_created_at` | `audit_logs` | "What did this user access" investigations |
| `ix_chat_messages_conversation_id_created_at` | `chat_messages` | Loading a conversation thread in order |
| `ix_diagnoses_diagnosis_code` | `diagnoses` | ICD-10 code lookups/reporting |

---

## 6. Constraints

- **`NOT NULL`** on every column that the domain requires (e.g. `appointments.scheduled_at`, `patient_profiles.date_of_birth`) — validated at the database, not just Pydantic, since the DB is the actual source of truth.
- **`UNIQUE`**: `users.username`, `users.email`, `users.uuid`; `doctor_profiles.license_number`; `hospital_information.registration_number`; `appointments (doctor_id, scheduled_at)`; `doctor_availability (doctor_id, day_of_week, start_time)`; every `uuid` column.
- **`CHECK`**: non-negative fees/experience (`doctor_profiles`), positive durations (`appointments.duration_minutes`, `doctor_availability.slot_duration_minutes`, `prescription_items.duration_days`), `end_time > start_time` (`doctor_availability`), positive file size (`files.file_size_bytes`), `day_of_week BETWEEN 0 AND 6`. **`patient_profiles.date_of_birth <= CURRENT_DATE` is *not* a DB-level `CHECK`** despite earlier design intent — MySQL rejects non-deterministic functions (`CURDATE()`) inside `CHECK` clauses outright (`Function or expression 'curdate()' cannot be used in the CHECK clause`); this is enforced instead as a Pydantic `field_validator` on `PatientProfileAdminUpdate` (`app/schemas/patient.py`). See §15.2 for the same class of MySQL `CHECK`-clause restriction.
- **Native `ENUM` types** for closed-set fields (`role`, `gender`, `blood_group`, `appointment_status`, `diagnosis_status`, etc.) instead of free-text or a lookup table — enforced at the storage layer, self-documenting in the schema, and cheaper than a joined lookup table for values that almost never change. **MySQL note (see §15)**: unlike PostgreSQL's named, shared `CREATE TYPE ... AS ENUM`, MySQL inlines the value list directly on each column (`col ENUM('a','b',...)`) — there is no separate type to `ALTER`. Adding/renaming a value is an `ALTER TABLE ... MODIFY COLUMN ... ENUM(...)` restating the full value list, applied per-column rather than once per named type. Still an Alembic migration either way; the practical difference is only in the DDL shape, not the workflow.
- **Advanced option, not implemented by default** — true appointment-overlap prevention (as opposed to exact-timestamp collision, which the current `UNIQUE(doctor_id, scheduled_at)` catches) used PostgreSQL's range-exclusion constraints in the original design:
  ```sql
  CREATE EXTENSION IF NOT EXISTS btree_gist;
  ALTER TABLE appointments ADD CONSTRAINT excl_appointments_doctor_overlap
      EXCLUDE USING gist (
          doctor_id WITH =,
          tsrange(scheduled_at, scheduled_at + (duration_minutes || ' minutes')::interval) WITH &&
      ) WHERE (status NOT IN ('cancelled'));
  ```
  MySQL has no `EXCLUDE USING gist` equivalent at all — the same guarantee on MySQL would need an application-level check (which `AppointmentService._validate_slot`'s `exists_overlapping` query already provides, at the service layer rather than a DB constraint) or a trigger. Left out of the schema on both engines to keep the design simple; the service-layer check is the actual current enforcement mechanism regardless of database.

---

## 7. Recommended Data Types

> **Engine note**: PostgreSQL-era table — see **§15** for the MySQL type mapping actually in effect (`UUID`→`CHAR(32)` via `sqlalchemy.Uuid`, `INET`→`VARCHAR(45)`, `JSONB`→`JSON`, `GENERATED ALWAYS AS IDENTITY`→`AUTO_INCREMENT`). `NUMERIC`, `DATE`, `TIME`, `VARCHAR(n)`, `TEXT`, `BOOLEAN`, and native `ENUM` are unaffected — MySQL supports all of them directly.

| Kind | Type | Notes |
|---|---|---|
| Surrogate PK | `BIGINT AUTO_INCREMENT` (was `GENERATED ALWAYS AS IDENTITY`) | Not `INT` (headroom for high-volume tables like `audit_logs`); see §15 for why `AUTO_INCREMENT` replaced `IDENTITY` |
| Public identifier | `CHAR(32)` via `sqlalchemy.Uuid` (was `UUID DEFAULT gen_random_uuid()`) | Generated Python-side (`uuid.uuid4()`), not a DB-side default — portable across engines unchanged; see §15 |
| Money | `NUMERIC(10,2)` | Never `FLOAT`/`REAL` for currency |
| Vital reading | `NUMERIC(7,2)` | Fixed precision beats float for anything that might be clinically compared/audited |
| Any date+time | `DATETIME` (was `TIMESTAMPTZ`) | MySQL has no timezone-aware timestamp type; the application always writes/reads UTC by convention instead — see §15 |
| Date-only fields | `DATE` | `date_of_birth`, `surgery_date`, `diagnosed_date`, `prescribed_date`, `report_date` — fixes the prototype's `String` date-of-birth column (`backend/models.py:70`), which can't be range-queried or validated |
| Time-only fields | `TIME` | `doctor_availability.start_time`/`end_time` |
| Short codes/enums | Native `ENUM` | See §6 |
| Free text, unbounded | `TEXT` | Notes, bios, summaries |
| Bounded text | `VARCHAR(n)` | Names, emails, filenames — bounds chosen generously but not unbounded, to keep index sizes predictable |
| Structured, variable-shape data | `JSON` (was `JSONB`) | `audit_logs.before_data`/`after_data` only — the one place true schema flexibility is needed; MySQL's `JSON` has no binary-storage variant the way Postgres's `JSONB` does, but supports the same query/index-via-generated-column patterns |
| IP addresses | `VARCHAR(45)` (was `INET`) | MySQL has no native IP-address type; 45 chars is the documented max length of a formatted IPv6 literal |
| File checksum | `CHAR(64)` | Fixed-length SHA-256 hex digest |
| Booleans | `BOOLEAN` | Fixes the prototype's `users.is_active` being an `Integer` (`backend/models.py:40`); MySQL's `BOOLEAN` is a `TINYINT(1)` alias, functionally identical for the ORM's purposes |

---

## 8. Naming Conventions

| Element | Convention | Example |
|---|---|---|
| Table names | plural, `snake_case` | `patient_profiles`, `medical_records` |
| Column names | singular, `snake_case` | `full_name`, `diagnosis_code` |
| Primary key | always `id` | — |
| Public-facing key | always `uuid` where present | — |
| Foreign key | `<singular_referenced_entity>_id` | `patient_id`, `doctor_id`, `medical_record_id` |
| Self-referencing FK | `parent_<entity>_id` | `parent_appointment_id` |
| Booleans | `is_<state>` | `is_active`, `is_read` |
| Timestamps | `<event>_at`, always `TIMESTAMPTZ` | `created_at`, `read_at`, `recorded_at` |
| Dates | `<event>_date`, `DATE` | `surgery_date`, `diagnosed_date` |
| Enum type names | `<name>_type` or a domain noun, matched 1:1 with a Python `enum.Enum` of the same name | `blood_group_type`, `appointment_status` |
| Header/line-item pairs | `<parent>` / `<parent_singular>_items` | `prescriptions` / `prescription_items` |
| Constraint names (enforced via Alembic `naming_convention`, see `base.py`) | `pk_<table>`, `fk_<table>_<column>_<ref_table>`, `uq_<table>_<column>`, `ix_<table>_<column>`, `ck_<table>_<label>` | `fk_appointments_doctor_id_doctor_profiles` |

This mirrors the SQLAlchemy `MetaData(naming_convention=...)` set in [`backend/app/db/base.py`](../backend/app/db/base.py), so Alembic autogenerate always produces the same deterministic constraint names as the hand-written DDL — avoids the common problem of migrations drifting from a "designed" schema over time.

---

## 9. Relationships Summary

- **1:1** — `users` ↔ `admin_profiles` / `doctor_profiles` / `patient_profiles` (exactly one profile per user, matching their `role`; enforced by `UNIQUE` on the FK, not just application logic).
- **1:N** — `hospital_information` → `doctor_profiles`; `doctor_profiles` → `doctor_availability`/`appointments`; `patient_profiles` → `appointments`/`medical_records`/`medical_reports`/`surgery_history`/`health_metrics`; `medical_records` → `diagnoses`/`prescriptions`; `prescriptions` → `prescription_items`; `chat_conversations` → `chat_messages`; `users` → `notifications`/`chat_conversations`/`files`.
- **Self-referencing 1:N** — `appointments.parent_appointment_id → appointments.id` (a follow-up points back to the appointment it follows).
- **Optional N:1 (nullable FK)** — `medical_records.appointment_id`, `prescriptions.diagnosis_id`, `medical_reports.file_id`/`medical_record_id`, `surgery_history.file_id`, `notifications.related_appointment_id`. These represent "may be linked to" relationships that shouldn't force a row to exist that doesn't yet have the association.
- **No M:N relationships** are needed in this domain as scoped — every many-to-many-*seeming* case (e.g. "a diagnosis can inform many prescriptions") turned out to be 1:N in practice (one diagnosis, several prescriptions over time referencing it), so no join tables were introduced.

---

## 10. Future Scalability

> **Engine note**: written during the PostgreSQL-era design; the MySQL-specific equivalent is called out inline below where the mechanism doesn't carry over directly. None of this section is implemented yet on either engine — it's forward-looking, not current state.

- **Partitioning**: `audit_logs`, `appointments`, `health_metrics`, and `chat_messages` are the tables most likely to grow unbounded. Once row counts justify it, convert to **native range partitioning by `created_at`/`scheduled_at`** (monthly or yearly) — MySQL (InnoDB) supports `PARTITION BY RANGE` directly, so this carries over from the original PostgreSQL plan without a design change, just different `ALTER TABLE ... PARTITION BY` syntax.
- **Archival, not deletion**: clinical tables use `RESTRICT`/soft-delete rather than hard delete (§4) specifically so an archival job (move rows older than N years to a cold-storage schema or object storage export) can run without ever violating retention requirements.
- **Read replicas**: reporting/analytics queries (admin dashboards, appointment-volume charts) should target a read replica once read volume grows, per `ARCHITECTURE.md` §15 — nothing in this schema prevents that; no triggers or logic exist that require read-your-writes beyond normal request scope. MySQL's native async/semi-sync replication covers this the same way Postgres streaming replication would have.
- **Connection pooling**: ProxySQL (MySQL's equivalent role to PgBouncer) in front of MySQL as concurrent connections grow (`ARCHITECTURE.md` §15).
- **Materialized views**: admin analytics (appointments per doctor per month, patient demographics) should be precomputed rather than aggregating the OLTP tables live on every dashboard load. MySQL has no native materialized view object (unlike Postgres's `CREATE MATERIALIZED VIEW`) — the equivalent is a plain summary table refreshed by a scheduled job (`EVENT` or an application-level cron), which is functionally the same outcome via one extra layer of manual refresh wiring.
- **Full-text search**: if searching `medical_records.notes`/`diagnoses.diagnosis_name` becomes a requirement, MySQL's native `FULLTEXT` index (InnoDB, 5.6+) with `MATCH ... AGAINST` is the direct equivalent of the originally-planned Postgres `tsvector`/`GIN` approach — additive, no redesign needed, just a different index type.
- **Row-level authorization defense-in-depth**: as defense-in-depth beyond the service-layer ownership checks in `ARCHITECTURE.md` §5, the original design considered Postgres Row-Level Security (RLS) policies on `patient_profiles`/`medical_records`/`diagnoses`. MySQL has no RLS equivalent at all — the same defense-in-depth goal on MySQL would need to be implemented as views scoped per DB role, or simply left as a service-layer-only control (the current state on both engines; RLS was never enabled). Not a regression from the original plan, since RLS was already noted there as "not enabled by default."
- **UUID strategy**: currently UUID v4 (random) for public identifiers. If insert throughput on high-volume tables (e.g., `appointments`, `medical_records`) becomes index-fragmentation-sensitive, UUID v7 (time-ordered) is a drop-in replacement that preserves index locality — a generator swap, not a schema change, on either engine.
- **Microservice extraction**: per `ARCHITECTURE.md` §16, `chat_conversations`/`chat_messages` are the first candidate for extraction into an owned database, since this schema already treats them as an isolated subgraph (only FK dependency is `users.id`, referenced by ID, not by join) — extraction means replacing that FK with an application-level reference, not restructuring the table.

---

## 11. Migration Path from the Current Prototype

The running prototype (`backend/models.py`, SQLite) has 5 tables: `users`, `doctor_profiles`, `patient_profiles`, `appointments`, `medical_records`. Mapping to this design:

| Prototype table/column | Target |
|---|---|
| `users.is_active` (`Integer`) | `users.is_active` (`BOOLEAN`) |
| `patient_profiles.date_of_birth` (`String`) | `patient_profiles.date_of_birth` (`DATE`) |
| `medical_records.diagnosis` (`String`), `.prescription` (`Text`) | Normalized into `diagnoses` and `prescriptions`/`prescription_items` |
| `medical_records.file_path` (`String`) | `files` table + `files.medical_record_id`, with storage-backend abstraction |
| *(none)* | 15 new tables added: `admin_profiles`, `hospital_information`, `doctor_availability`, `diagnoses`, `prescriptions`, `prescription_items`, `medical_reports`, `surgery_history`, `health_metrics`, `files`, `notifications`, `chat_conversations`, `chat_messages`, `audit_logs`, `user_activity_logs` |

Applied as a sequence of reviewed Alembic migrations against the database target (originally PostgreSQL; MySQL from Module 11 onward — see §15), per `ARCHITECTURE.md` §6 and §13 — never `Base.metadata.create_all()` in production.

---

## 12. Verification Notes

- **SQLAlchemy models**: imported directly with SQLAlchemy 2.0.35 (`python -c "import app.models; from app.db.base import Base; print(len(Base.metadata.tables))"`) — resolves to all 22 tables (20 original + `refresh_tokens`/`password_reset_tokens`, Module 6) with no mapper/relationship errors.
- **Enum value mapping caught and fixed during review**: SQLAlchemy's `Enum(python_enum)` maps enum labels from each member's **name** by default, not its `.value`, on the engines where this distinction is observable. Every enum here has matching name/value pairs (e.g. `admin = "admin"`) *except* `BloodGroupType` (`a_pos = "A+"`, name ≠ value, since `+`/`-` aren't valid Python identifiers) — without `values_callable=lambda e: [m.value for m in e]` on that one column, the ORM would have generated/expected labels like `a_pos` while the schema defines `'A+'`, silently breaking every insert. Fixed in `app/models/profile.py`.
- **DDL**: reviewed statement-by-statement for FK creation order, `ON DELETE` policy consistency, and enum-type/index-name alignment with the ORM layer. No live database (PostgreSQL originally, MySQL currently) has been available in this environment at any point in this project — every migration, including the current MySQL baseline (§15), was verified exclusively via `CreateTable(...).compile(dialect=...)`/`CreateIndex(...).compile(dialect=...)` DDL compilation and `alembic upgrade head --sql` offline rendering, never executed against a live server. **Running the current MySQL migration against a real MySQL 8+ instance is the one verification step still outstanding** — recommended as the first thing to do once a MySQL server is available, before relying on this schema for real data.

---

## 13. Authentication & Session Tables (added in Module 6 — Authentication)

**Status:** Architectural extension to the 20-table design above, added when implementing JWT authentication. Not part of the original schema — documented here, with its own ORM file (`backend/app/models/security.py`); its own Alembic migration (originally `0002_add_auth_tokens.py`, chained after `0001_initial_schema.py`) was folded into the single MySQL baseline migration when the project migrated engines — see §15 — so these two tables are created by `0001_initial_mysql_schema.py` today, alongside every other table, not by a separate migration. `schema.sql`'s companion DDL is intentionally *not* duplicated for these two tables; this section is their authoritative reference, mirroring how `schema.sql` is authoritative for the original 20 (with the caveat in §15 that `schema.sql` itself is now a historical PostgreSQL-era reference, not the applied schema).

**Why these tables exist:** `ARCHITECTURE.md` §5 originally specified refresh-token revocation via a Redis denylist keyed by `jti`. This build's tech stack has no Redis — a deliberate constraint for a system that must "run locally using only Python and MySQL" (see `BACKEND_ARCHITECTURE.md`'s config section for the full deviation note). The relational database is this system's only durable store, so revocable session state is modeled as two ordinary tables instead of a Redis structure — keeping "the database is always the source of truth" true for authentication sessions, not just clinical data.

### `refresh_tokens`

One row per issued refresh token. Rotated, never updated in place: each `POST /auth/refresh` call revokes the presented token and inserts a new row, linked via `replaced_by_token_id` — the same rotation-chain pattern `appointments.parent_appointment_id` uses for follow-ups (self-referencing FK, §2).

| Column | Type | Notes |
|---|---|---|
| `id` | `BIGINT AUTO_INCREMENT` | PK |
| `user_id` | `BIGINT NOT NULL` | FK → `users.id`, `ON DELETE CASCADE` (a deleted user's sessions are meaningless) |
| `token_hash` | `VARCHAR(255) NOT NULL UNIQUE` | SHA-256 hex digest of the opaque token — the raw token is **never** persisted, mirroring `users.hashed_password` never being the plaintext password |
| `issued_at` | `DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP` | |
| `expires_at` | `DATETIME NOT NULL` | Indexed for cleanup/expiry queries |
| `revoked_at` | `DATETIME NULL` | Set on logout or rotation; `NULL` = still active |
| `replaced_by_token_id` | `BIGINT NULL` | Self-referencing FK → `refresh_tokens.id`, `ON DELETE SET NULL` — set when this token was superseded by rotation |
| `remember_me` | `BOOLEAN NOT NULL DEFAULT FALSE` | Selects the expiry window at issuance (`REFRESH_TOKEN_EXPIRE_DAYS` vs `REMEMBER_ME_REFRESH_TOKEN_EXPIRE_DAYS`) |
| `ip_address` | `VARCHAR(45) NULL` | Caller's IP at issuance, for session review/anomaly detection |
| `user_agent` | `VARCHAR(500) NULL` | Caller's `User-Agent` at issuance |

Indexes: `ix_refresh_tokens_user_id` (list a user's sessions), `ix_refresh_tokens_expires_at` (future cleanup job for expired rows), plus the implicit unique index on `token_hash`.

### `password_reset_tokens`

One row per issued password-reset token. Single-use, enforced via `used_at` rather than deletion, so a reused/replayed token is auditable rather than silently absent.

| Column | Type | Notes |
|---|---|---|
| `id` | `BIGINT AUTO_INCREMENT` | PK |
| `user_id` | `BIGINT NOT NULL` | FK → `users.id`, `ON DELETE CASCADE` |
| `token_hash` | `VARCHAR(255) NOT NULL UNIQUE` | SHA-256 hex digest; same rationale as `refresh_tokens.token_hash` |
| `expires_at` | `DATETIME NOT NULL` | Short-lived (`PASSWORD_RESET_TOKEN_EXPIRE_MINUTES`, default 30 min) |
| `used_at` | `DATETIME NULL` | Set on successful reset; `NULL` = still valid |
| `created_at` | `DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP` | |

Index: `ix_password_reset_tokens_user_id`.

### Design notes

- **Hashing choice**: both tables hash with SHA-256 (`app.core.security.hash_token`), not bcrypt. Unlike a human-chosen password, the raw value is a 384-bit random token (`secrets.token_urlsafe(48)`) — bcrypt's deliberate slowness protects against brute-forcing a *low-entropy* secret, which doesn't apply here and would only add latency.
- **`ON DELETE CASCADE` on `user_id`** (both tables): consistent with `admin_profiles`/`doctor_profiles`/`patient_profiles` → `users` (§4) — session/reset artifacts are meaningless once the owning account is gone, unlike clinical records which use `RESTRICT`.
- **Not modeled as JWTs**: refresh and reset tokens are opaque random strings, not signed JWTs, specifically *because* they need server-side revocation/single-use tracking via these tables regardless — a signed-but-still-DB-checked JWT would add encoding complexity with no additional security benefit. Access tokens remain signed JWTs (stateless, short-lived, never persisted) exactly as `ARCHITECTURE.md` §5 specifies.
- **Future scalability**: if this system ever moves to a multi-instance deployment, `Limiter(storage_uri="redis://...")` and a Redis-backed denylist are drop-in replacements for the in-memory rate limiter and these two tables respectively (per `BACKEND_ARCHITECTURE.md`'s deviation note) — nothing about the surrounding schema needs to change to support that migration.

## 14. `activity_type` Enum Extension (added in Module 8 — User Management)

`account_deactivated` was already a value in `activity_type` (§13's `user_activity_logs`), but its inverse was not — reactivating an account (`POST /admin/users/{id}/reactivate`) had no distinct event of its own and would otherwise have been logged as an indistinguishable generic `profile_update`, which is a real gap for a security-relevant audit trail (an admin should be able to answer "who reactivated this account and when" as precisely as "who deactivated it").

**Change**: added `account_reactivated` to the `activity_type` enum, mirrored in `app.models.enums.ActivityType`. No new table, no column change — an additive enum value only.

**Historical note**: originally shipped as its own migration (`alembic/versions/0003_add_account_reactivated_activity_type.py`, using PostgreSQL's `ALTER TYPE activity_type ADD VALUE`) with a `downgrade()` that intentionally raised rather than silently no-op-ing, since PostgreSQL has no `ALTER TYPE ... DROP VALUE`. That migration file no longer exists — when the project migrated to MySQL (§15), all migrations through Module 11 were squashed into one fresh baseline (`0001_initial_mysql_schema.py`), and `account_reactivated` is simply one of the nine values already listed in that baseline's inline `activity_type ENUM(...)` column definition, generated from `ActivityType`'s current member list. The design decision documented above (why this value was added) is unaffected — only which migration file creates it changed.

---

## 15. MySQL Migration Notes (Module 11 — database engine change)

**Status**: this project ran against PostgreSQL from Module 1 through Module 10. Starting with Module 11, the target database engine changed to **MySQL** (project-level decision — PostgreSQL is no longer used anywhere in this stack). This section is the authoritative record of what changed and why; §§1–14 above describe the original PostgreSQL-era design and are cross-referenced from here rather than rewritten line-by-line, since the *design intent* behind every decision (why a surrogate PK, why UUIDs are public identifiers, why `ON DELETE` policy is per-relationship, why enums instead of lookup tables) is unchanged — only the storage-engine-specific syntax is.

### 15.1 Why a squashed baseline, not ported migrations

Migrations `0001_initial_schema.py` through `0004_appointment_status_expansion.py` (PostgreSQL) were replaced by a single new migration, `0001_initial_mysql_schema.py`, rather than mechanically porting each one's raw SQL to MySQL syntax:

- **No live database has ever existed for this project**, on either engine — every migration was verified exclusively via offline SQL rendering (`alembic upgrade head --sql`) and DDL compilation, never applied to a real server. There is no deployment history or production data a squash could lose.
- **Some of the old migrations' raw DDL has no MySQL equivalent at all.** `ALTER TYPE activity_type ADD VALUE` (0003) and `ALTER TYPE appointment_status RENAME VALUE`/`ADD VALUE` (0004) are PostgreSQL-only syntax — MySQL has no separate named enum type to `ALTER` in the first place (see §15.3). Porting these would mean writing a *different* sequence of `ALTER TABLE ... MODIFY COLUMN` statements that reconstruct the same end state a fresh baseline already gives directly, for no benefit.
- **Generating the migration directly from `Base.metadata`** (compiling `CreateTable`/`CreateIndex` for every table with SQLAlchemy's MySQL dialect, rather than hand-typing 22 tables' worth of `op.create_table(...)` calls) eliminates transcription risk entirely — the migration is guaranteed to match what the ORM actually expects at runtime, because it *is* derived from the ORM's own metadata.

### 15.2 Type mapping

| PostgreSQL (original) | MySQL (current) | Notes |
|---|---|---|
| `BIGINT GENERATED ALWAYS AS IDENTITY` | `BIGINT AUTO_INCREMENT` | `sqlalchemy.Identity()` has no MySQL dialect rendering — MySQL's `AUTO_INCREMENT` is what a plain `autoincrement=True` integer PK already produces, so the mixin's explicit `Identity()` construct was removed rather than kept as dead code. See `app/models/mixins.py`'s `PKMixin`. |
| `UUID DEFAULT gen_random_uuid()` (`sqlalchemy.dialects.postgresql.UUID`) | `CHAR(32)` (`sqlalchemy.Uuid(as_uuid=True)`) | `sqlalchemy.Uuid` is the dialect-agnostic SQLAlchemy 2.0 type built for exactly this: native `UUID` on PostgreSQL, `CHAR(32)` hex storage on MySQL, identical `uuid.UUID` Python objects either way. Generation was already Python-side (`default=uuid_pkg.uuid4`, not a `server_default`), so no behavior changed, only the column type. See `app/models/mixins.py`'s `PublicIdMixin`. |
| `INET` | `VARCHAR(45)` | MySQL has no IP-address column type. 45 chars is the documented max length of a formatted IPv6 address literal. Affects `refresh_tokens.ip_address`, `audit_logs.ip_address`, `user_activity_logs.ip_address`. |
| `JSONB` | `JSON` | MySQL 5.7.8+/8.0 has a native `JSON` type with no binary-storage (`JSONB`) variant; SQLAlchemy's dialect-agnostic `sqlalchemy.JSON` renders to it directly. Affects `audit_logs.before_data`/`after_data`. |
| `TIMESTAMPTZ` | `DATETIME` | MySQL has no timezone-aware timestamp type. The application always writes and reads UTC by convention (every `datetime.now(...)` call in the codebase already passes `timezone.utc` explicitly) — MySQL just persists the wall-clock value with no attached tz metadata, which is the standard, well-understood MySQL pattern for this. `DateTime(timezone=True)` is left in the ORM type declarations rather than changed to `DateTime()`; SQLAlchemy's MySQL dialect simply ignores the flag (compiles to plain `DATETIME`) rather than erroring, so the declaration remains harmlessly self-documenting about the UTC convention without implying a feature MySQL doesn't have. |
| Native `CREATE TYPE ... AS ENUM`, referenced by name from multiple columns | Inline `ENUM(...)` per column | PostgreSQL's enum is a separate named type, shared across every column that uses it. MySQL inlines the value list directly into each column's definition — there is no shared type to reference or `ALTER`. Functionally equivalent for the ORM (`sqlalchemy.Enum(PythonEnum)` renders correctly on both dialects with zero model code changes); the only practical difference is at the raw-DDL level, covered in §15.3. |
| `VARCHAR` with no length (`hospital_information.address`) | `TEXT` | Not actually a PostgreSQL-vs-MySQL difference — this was a **pre-existing latent bug** the MySQL migration surfaced: PostgreSQL silently accepts an unbounded `VARCHAR`, MySQL requires an explicit length on `VARCHAR` and rejects a bare one outright. `docs/DATABASE_DESIGN.md`/`schema.sql` had always documented this column as `TEXT`; the ORM model just hadn't matched that doc. Fixed at the model, which also fixes the doc/model drift, not just the MySQL compile error. |
| `DEFAULT now()` (`server_default=func.now()`) | `DEFAULT CURRENT_TIMESTAMP` (`server_default=func.current_timestamp()`) | **A real correctness bug, not a cosmetic rename.** SQLAlchemy's MySQL dialect compiles `func.now()` literally to `now()` in DDL — but bare `DEFAULT now()` (a function call, unparenthesized) is **invalid MySQL syntax**: MySQL's `CREATE TABLE` grammar only special-cases the literal keyword `CURRENT_TIMESTAMP` as a parenthesis-free default; any other expression, including a call to `NOW()`, must be wrapped in parentheses (`DEFAULT (NOW())`, valid only on MySQL 8.0.13+). This would have made every table's `CREATE TABLE` statement fail outright on a real MySQL server. Caught by the DDL-compilation verification pass (§15.4) before it ever reached a live database, and fixed at the source (`func.now()` → `func.current_timestamp()`, which SQLAlchemy compiles to the bare, always-valid `CURRENT_TIMESTAMP` keyword) across every model that used it — `mixins.py` (`TimestampMixin`), `audit.py`, `chat.py`, `file.py`, `medical_record.py`, `notification.py`, `reports.py`, `security.py`. |
| `CHECK (date_of_birth <= CURRENT_DATE)` | No DB-level `CHECK` — Pydantic `field_validator` instead | **Only caught against a real running MySQL server, not by DDL-compilation review.** `CURDATE()`/`CURRENT_DATE` are non-deterministic (their result depends on when the statement runs), and MySQL's `CHECK` clause grammar rejects any non-deterministic function outright: `Function or expression 'curdate()' cannot be used in the CHECK clause`. Unlike the `DEFAULT now()` bug above, SQLAlchemy's DDL compiler happily renders this `CheckConstraint` with no error — MySQL itself is the only thing that rejects it, at `CREATE TABLE` execution time. Fixed by removing the constraint from `PatientProfile.__table_args__` (`app/models/profile.py`) and adding the equivalent check as a `field_validator` on `PatientProfileAdminUpdate` (`app/schemas/patient.py`). Worth remembering for any future `CHECK` constraint: PostgreSQL permits volatile functions in `CHECK` far more liberally than MySQL does. |

### 15.3 Enum values change shape, not workflow

Adding a new enum value (like `activity_type.account_reactivated`, §14) used to be a PostgreSQL `ALTER TYPE activity_type ADD VALUE 'account_reactivated'` — a statement that alters one named type shared by every column using it. On MySQL there is no shared type: the fix is `ALTER TABLE user_activity_logs MODIFY COLUMN activity_type ENUM('login_success', ..., 'account_reactivated') NOT NULL`, restating the full value list on that one column. Still exactly one Alembic migration either way — only the DDL shape differs, and only columns that actually use the changed enum need touching (there's no cross-column type to keep in sync, since there was never a shared type to begin with).

### 15.4 Verification performed

Every table and index was verified with SQLAlchemy's own MySQL dialect compiler before being written into the migration — no live MySQL server was used or is available in this environment (same constraint that has applied to every migration in this project, PostgreSQL included):

```python
from sqlalchemy.schema import CreateTable, CreateIndex
from sqlalchemy.dialects import mysql

for table in Base.metadata.sorted_tables:
    CreateTable(table).compile(dialect=mysql.dialect())      # raises on any incompatible column/type
    for index in table.indexes:
        CreateIndex(index).compile(dialect=mysql.dialect())
```

This pass caught both real bugs documented in §15.2's table (the unbounded `VARCHAR` and the invalid `DEFAULT now()`) before they were ever written into migration DDL — both would otherwise have only surfaced as a runtime `CREATE TABLE` failure against a real MySQL server. The full migration was then rendered end-to-end through Alembic's own offline mode (`alembic upgrade head --sql`) to confirm it executes as one coherent unit, and the full backend test suite (223 tests as of Module 11) was re-run after every model change — all passing, since none of the test suite touches a live database (every test mocks repositories or uses the FastAPI `TestClient` against mocked dependency overrides, per the pattern established since Module 6).

**Outstanding**: as with every prior migration in this project, running `0001_initial_mysql_schema.py` against a real MySQL 8+ instance has not been done (none was available). This is the recommended first verification step once a MySQL server is reachable, before relying on this schema for real data — see `backend/README.md`'s setup instructions for how to point `DATABASE_URL` at a local MySQL instance and run `alembic upgrade head`.

### 15.5 Driver, character set, and connection settings

- **Driver**: `pymysql` (pure-Python) rather than `mysqlclient`/`mysql-connector-python` — installable via `pip` with no MySQL client library/headers required on the host machine, which matters for this project's "runs locally, no Docker" constraint. `cryptography` is an additional required dependency — MySQL 8's default `caching_sha2_password` auth plugin needs it to authenticate at all.
- **Character set**: `?charset=utf8mb4` on `DATABASE_URL` — MySQL's plain `utf8` is a historical 3-byte-max encoding that cannot represent the full Unicode range (notably most emoji and some CJK characters); `utf8mb4` is the actual full-Unicode UTF-8 and has been the recommended default since MySQL 5.5.3.
- **Connection recycling**: `pool_recycle=3600` added to the engine (`app/db/session.py`) — MySQL's `wait_timeout` closes idle connections server-side without notifying the client (default 8 hours, often much lower on managed instances); recycling pooled connections proactively avoids handing out one the server has already dropped, on top of the existing `pool_pre_ping=True`.

---

## 16. Live-Database Verification (Modules 12–20)

Every module from Medical Records (12) through Dashboard Integration (20)
was verified against a real, running MySQL instance (`smartcare_dev`), not
only the mocked unit-test suite — each module's checkpoint booked real
appointments, created real accounts, and round-tripped real HTTP requests
before moving to the next module. This caught two real bugs the schema
itself, not just application code, needed to fix:

- **`notifications` was missing `uuid`/`PublicIdMixin` entirely** (§3, §15.2
  neighbor tables all have it) — found when Module 17's
  `POST /notifications/{notification_uuid}/read` needed a public id to
  resolve against and there wasn't one. Fixed at the model
  (`app/models/notification.py`), the baseline migration
  (`alembic/versions/0001_initial_mysql_schema.py`), `schema.sql` (§15's
  reference copy), and via a live `ALTER TABLE notifications ADD COLUMN
  uuid ...` against the already-provisioned dev database (table was empty
  at the time — no data migration was needed).
- **`patient_profiles`'s `date_of_birth <= CURRENT_DATE` CHECK constraint**
  — see the dedicated row added to §15.2's type-mapping table; MySQL
  rejects non-deterministic functions in `CHECK` clauses, which PostgreSQL
  (the original design target) does not.

Both are the kind of bug that only a real database catches — DDL-compiles-cleanly-but-`CREATE TABLE`-fails-at-runtime (the CHECK constraint) or a real client request needing a column that silently doesn't exist (the missing `uuid`) — neither surfaces from reading the model code or running the mocked test suite alone. This is the reasoning documented throughout this session's build for treating live-MySQL verification as a required checkpoint per module, not an optional nice-to-have.
- **Storage engine**: no explicit `ENGINE=InnoDB` clause on any table — InnoDB has been MySQL's default storage engine since 5.5 (over a decade), and InnoDB is required for the foreign-key constraints every table in this schema declares, so an explicit clause would be redundant on any realistically-supported target version.
