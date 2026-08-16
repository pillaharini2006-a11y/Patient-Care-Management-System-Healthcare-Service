# AI Chatbot — Tool Design Specification

**Scope:** tool-calling contract only (design, not implementation). No code.
**Companion files:**
- [`ARCHITECTURE.md`](ARCHITECTURE.md) §7 — AI Chatbot Integration Layer this document extends (`LLMProvider`, context scoping, guardrails).
- [`DATABASE_DESIGN.md`](DATABASE_DESIGN.md) — table/column names, indexes, and FK policy referenced throughout.

> **As delivered (Module 18):** only the **read** tools in the catalog
> below were implemented — `app/ai/tools.py`'s `build_tools()` returns
> `list_doctors` (all roles), `list_my_appointments`,
> `list_my_prescriptions`, `list_my_medical_records`,
> `list_my_health_metrics` (patient), `list_assigned_appointments`
> (doctor), and `get_analytics_summary` (admin). Every **write** tool
> below (`book_appointment`, prescribing, diagnosing, cancelling, account
> management, etc.) and the confirmation-turn protocol in §1's "Read vs.
> write tools" row and §"Write Tool Confirmation Flow" are the accepted
> design for a **future** increment — deferred deliberately, not an
> oversight, since the confirmation-turn UX (a mid-conversation "yes,
> proceed" the frontend's simple `st.chat_input` loop doesn't yet model)
> deserved its own focused pass rather than a rushed implementation
> alongside 8 other modules in one session. Every rule in §1 *other* than
> the read/write split (identity injection, permission enforcement,
> validation, audit logging, response envelope, rate limiting) is fully
> implemented for the read tools that do exist.

Every tool below is a function the LLM can call mid-conversation (Anthropic tool-use / function-calling pattern). The chatbot never queries the database directly — each tool is a thin wrapper around one **service-layer** method (`app/services/*`), which is the same service layer the REST API uses, so authorization and business rules are defined once and can never drift between the two entry points.

---

## 1. Conventions Applied to Every Tool

| Concern | Rule |
|---|---|
| **Identity injection** | `current_user` (id, role, and — if applicable — `patient_profile.id`/`doctor_profile.id`) comes from the verified JWT attached to the chat session, never from a tool argument. A patient/doctor tool never accepts `patient_id`/`doctor_id` as "which record to act on for me" — that would let a prompt-injected message impersonate another user. Only *doctor-viewing-a-patient* and *admin* tools accept a target id, and those are ownership/role-checked in the service layer (`ARCHITECTURE.md` §5). |
| **Permission enforcement** | Two layers, same as the REST API: (1) role gate — is this tool even registered for this role's tool list; (2) object-level ownership check inside the service method (e.g. "does this doctor have an appointment/record with this patient"). Role gating alone is UX, not security — both layers are mandatory. |
| **Validation** | Pydantic schema per tool (mirrors the DB `CHECK`/`NOT NULL`/enum constraints in `DATABASE_DESIGN.md` §6) validates arguments before the service layer is ever called. Free-text arguments used in `ILIKE` search are parameter-bound by the ORM — never string-concatenated. |
| **Read vs. write tools** | Write tools (booking, prescribing, diagnosing, cancelling) must have the LLM restate the action and get an explicit user confirmation turn before the tool is actually invoked — this is a system-prompt/orchestration rule, not something enforced by the tool schema itself. |
| **Audit logging** | Every tool call — read or write — is logged with `(user_id, tool_name, arguments_hash, entity_type, entity_id, timestamp)`. Any tool touching `medical_records`/`diagnoses`/`prescriptions`/`medical_reports`/`surgery_history`/`health_metrics`/`patient_profiles` additionally writes a row to `audit_logs`, exactly as a REST call to the equivalent endpoint would — the chatbot is not a lower-scrutiny path than the API. |
| **Response envelope** | Every tool returns `{ "ok": true, "data": {...} }` or `{ "ok": false, "error": {"code", "message"} }`. The LLM turns `data` into natural language; it never sees or repeats raw error stack traces (`ARCHITECTURE.md` §10). |
| **Pagination** | List tools default to a small page (10–20) and cap `page_size` (usually ≤50) — keeps prompt context small and bounds the cost of a single tool call. |
| **Rate limiting** | All tools share the per-user chatbot rate limit (`ARCHITECTURE.md` §7); write tools additionally have a tighter per-action limit (e.g. ≤5 booking attempts/hour) to blunt abuse/spam. |
| **Service layer** | Named per the module boundaries in `ARCHITECTURE.md` §16: `patient_service`, `doctor_service`, `appointment_service`, `medical_record_service`, `admin_service`, `analytics_service`, `audit_service`, `notification_service`, `file_service`. Each calls its matching `*_repository` — the chatbot tool handler never imports a repository directly. |

---

## 2. Patient Tools

#### `list_doctors`
- **Purpose:** Browse the hospital's doctor directory.
- **Inputs:** `hospital_id?` (int), `page` (default 1), `page_size` (default 20, max 50).
- **Outputs:** `items[]: {doctor_id(uuid), full_name, specialization, hospital_name, years_experience, consultation_fee}`, `total`.
- **Permissions:** any authenticated user; directory is not ownership-scoped.
- **Validation:** `page_size` clamped; `hospital_id` must exist if given.
- **DB queries:** `SELECT ... FROM doctor_profiles JOIN users JOIN hospital_information WHERE users.is_active = true ORDER BY full_name LIMIT/OFFSET`.
- **Service layer:** `doctor_service.list_doctors()` → `doctor_repository.list_active()`.
- **Expected response:** Bulleted directory (name, specialty, fee); if the list is long, nudge toward `search_doctors`/`search_specialty`.
- **Example:** "Who are the doctors here?" → `list_doctors()` → "We have 8 doctors: Dr. Rao (Cardiology, ₹800)…"

#### `search_doctors`
- **Purpose:** Free-text search by doctor name.
- **Inputs:** `query` (str, 2–100 chars, required), `page`, `page_size`.
- **Outputs:** `items[]` (same shape as `list_doctors`) + `total`.
- **Permissions:** any authenticated user.
- **Validation:** trimmed, min length 2.
- **DB queries:** `SELECT ... FROM doctor_profiles JOIN users WHERE full_name ILIKE :q`.
- **Service layer:** `doctor_service.search_doctors(query)`.
- **Expected response:** Ranked matches, or "no doctor matched — try a specialty instead."
- **Example:** "find dr sharma" → `search_doctors(query="sharma")` → one match returned.

#### `search_specialty`
- **Purpose:** Find doctors by medical specialty/department.
- **Inputs:** `specialty` (str, required), `available_only` (bool, default false).
- **Outputs:** `items[]: {doctor_id, full_name, specialization, next_available_slot?}`, `total`.
- **Permissions:** any authenticated user.
- **Validation:** specialty matched case-insensitively against `ix_doctor_profiles_specialization`.
- **DB queries:** `SELECT ... FROM doctor_profiles WHERE specialization ILIKE :specialty` [+ `doctor_availability` join for `next_available_slot`].
- **Service layer:** `doctor_service.search_by_specialty(specialty, available_only)`.
- **Expected response:** List grouped by specialty; on zero matches, suggest the closest known specialty names.
- **Example:** "I need a skin doctor" → `search_specialty(specialty="dermatology")`.

#### `upcoming_appointments`
- **Purpose:** The caller's own future (pending/confirmed) appointments.
- **Inputs:** `limit` (default 10).
- **Outputs:** `items[]: {appointment_id, doctor_name, specialization, scheduled_at, status, appointment_type, is_follow_up}`.
- **Permissions:** patient; self-scoped via `current_user.patient_profile.id`.
- **Validation:** `limit` clamped 1–50.
- **DB queries:** `SELECT ... FROM appointments JOIN doctor_profiles JOIN users WHERE patient_id=:self AND status IN ('pending','confirmed') AND scheduled_at >= now() ORDER BY scheduled_at` (uses `ix_appointments_patient_id_scheduled_at`).
- **Service layer:** `appointment_service.list_upcoming_for_patient(patient_id)`.
- **Expected response:** Chronological list with a relative countdown ("in 3 days"); says so plainly if none.
- **Example:** "when's my next appointment" → returns one row, 3 days out.

#### `completed_appointments`
- **Purpose:** Past completed visits (a lighter view than full history).
- **Inputs:** `from_date?`, `to_date?`, `limit` (default 20).
- **Outputs:** `items[]: {appointment_id, doctor_name, scheduled_at, reason, has_medical_record}`.
- **Permissions:** patient; self-scoped.
- **Validation:** `from_date <= to_date`; range capped at 5 years.
- **DB queries:** `SELECT ... FROM appointments WHERE patient_id=:self AND status='completed' ORDER BY scheduled_at DESC`.
- **Service layer:** `appointment_service.list_completed_for_patient(patient_id, from_date, to_date)`.
- **Expected response:** Recent-first list, points to `appointment_history`/`prescriptions` for detail.
- **Example:** "show my past visits this year."

#### `appointment_history`
- **Purpose:** Full appointment timeline including cancelled/no-show — the audit-style view.
- **Inputs:** `status_filter?` (enum), `from_date?`, `to_date?`, `page`/`page_size`.
- **Outputs:** `items[]: {appointment_id, doctor_name, scheduled_at, status, reason, cancellation_reason?, follow_up_of?}`.
- **Permissions:** patient; self-scoped.
- **Validation:** `status_filter` must be a valid `appointment_status` enum value.
- **DB queries:** `SELECT ... FROM appointments WHERE patient_id=:self [AND status=:f] ORDER BY scheduled_at DESC`.
- **Service layer:** `appointment_service.get_history_for_patient(...)`.
- **Expected response:** Full timeline; cancelled entries called out distinctly.
- **Example:** "have I ever cancelled an appointment with Dr. Lee?"

#### `health_summary`
- **Purpose:** One-shot snapshot: latest vitals, active diagnoses, current prescriptions, blood group.
- **Inputs:** none.
- **Outputs:** `{blood_group, latest_vitals: [{metric_type, value, unit, recorded_at}], active_diagnoses: [...], active_prescriptions: [...]}`.
- **Permissions:** patient; self-scoped.
- **Validation:** read-only aggregate, none needed.
- **DB queries:** latest row per `metric_type` from `health_metrics` (via `ix_health_metrics_patient_type_time`); `diagnoses` with `status='active'` joined through `medical_records`; `prescriptions` still within their course; `blood_group` from `patient_profiles`.
- **Service layer:** `patient_service.get_health_summary(patient_id)`.
- **Expected response:** Short narrative card, always closes with "not a substitute for medical advice."
- **Example:** "give me a quick health overview."

#### `health_trends`
- **Purpose:** Time-series for one vital, for charting.
- **Inputs:** `metric_type` (enum: `blood_pressure`/`heart_rate`/`weight`/`spo2`/`temperature`/`blood_glucose`…), `from_date?`, `to_date?` (default last 90 days).
- **Outputs:** `{metric_type, unit, points: [{recorded_at, value}], min, max, avg}`.
- **Permissions:** patient; self-scoped.
- **Validation:** `metric_type` restricted to enum; range capped at 2 years.
- **DB queries:** `SELECT ... FROM health_metrics WHERE patient_id=:self AND metric_type=:t AND recorded_at BETWEEN ... ORDER BY recorded_at` (`ix_health_metrics_patient_type_time`).
- **Service layer:** `patient_service.get_health_trend(patient_id, metric_type, range)`.
- **Expected response:** Trend description ("your BP has trended down over 3 months"); UI renders the actual chart.
- **Example:** "how has my weight changed this year."

#### `prescriptions`
- **Purpose:** List the patient's prescriptions with medicine line items.
- **Inputs:** `active_only` (bool, default true), `limit`.
- **Outputs:** `items[]: {prescription_id, prescribed_date, doctor_name, diagnosis_name?, medicines: [{name, dosage, frequency, duration_days}]}`.
- **Permissions:** patient; self-scoped.
- **DB queries:** `SELECT ... FROM prescriptions JOIN prescription_items JOIN doctor_profiles WHERE patient_id=:self ORDER BY prescribed_date DESC`.
- **Service layer:** `medical_record_service.list_prescriptions_for_patient(patient_id, active_only)`.
- **Expected response:** Current medicines first, dosage restated verbatim from the record; instructs the patient to follow the prescribing doctor's directions, never adds dosing advice of its own.
- **Example:** "what medicines am I currently on."

#### `reports`
- **Purpose:** List/retrieve lab, radiology, and pathology reports.
- **Inputs:** `report_type?` (enum), `from_date?`, `to_date?`, `limit`.
- **Outputs:** `items[]: {report_id, report_type, report_date, ordered_by_doctor, file_name, download_url}`.
- **Permissions:** patient; self-scoped.
- **DB queries:** `SELECT ... FROM medical_reports JOIN files WHERE patient_id=:self ORDER BY report_date DESC`.
- **Service layer:** `medical_record_service.list_reports_for_patient(...)` → `file_service.get_signed_url(file_id)` per row.
- **Expected response:** List with short-lived download links; notes the link will expire.
- **Example:** "send me my last blood test report."

#### `surgery_history`
- **Purpose:** List past surgical procedures.
- **Inputs:** `limit`.
- **Outputs:** `items[]: {surgery_id, procedure_name, surgery_date, surgeon_name, hospital_name, notes, has_file}`.
- **Permissions:** patient; self-scoped.
- **DB queries:** `SELECT ... FROM surgery_history JOIN doctor_profiles WHERE patient_id=:self ORDER BY surgery_date DESC`.
- **Service layer:** `medical_record_service.list_surgeries_for_patient(patient_id)`.
- **Expected response:** Chronological list.
- **Example:** "have I had any surgeries on record."

#### `book_appointment` — **write**
- **Purpose:** Book a new appointment with a chosen doctor.
- **Inputs:** `doctor_id` (uuid, required), `scheduled_at` (ISO datetime, required), `reason` (str, 5–500 chars, required), `appointment_type` (enum, default `consultation`).
- **Outputs:** `{appointment_id, status: "pending", doctor_name, scheduled_at}`.
- **Permissions:** patient; self-scoped; `doctor_id` must reference an active doctor.
- **Validation:** `scheduled_at` in the future and inside the doctor's `doctor_availability` window; no collision with an existing booking (`uq_appointments_doctor_slot`); `reason` length-bounded; per-user booking rate limit.
- **DB queries:** `SELECT` `doctor_availability` (slot validity) + `appointments` (collision check); `INSERT INTO appointments (...)`.
- **Service layer:** `appointment_service.book_appointment(patient_id, doctor_id, scheduled_at, reason, type)` — raises `ConflictError` on double-book.
- **Expected response:** Confirms the booking, states it's pending confirmation, mentions the notification that will follow; on conflict, explains the slot is taken and offers to check other times.
- **Example:** "book me with Dr. Sharma next Tuesday at 10am" → LLM resolves the doctor and restates date/time for confirmation → `book_appointment(...)` → "Booked — pending Dr. Sharma's confirmation."

---

## 3. Doctor Tools

#### `today_appointments`
- **Purpose:** Today's schedule.
- **Inputs:** none.
- **Outputs:** `items[]: {appointment_id, patient_name, scheduled_at, status, reason, is_follow_up}`.
- **Permissions:** doctor; self-scoped via `current_user.doctor_profile.id`.
- **DB queries:** `SELECT ... FROM appointments JOIN patient_profiles JOIN users WHERE doctor_id=:self AND scheduled_at::date = CURRENT_DATE ORDER BY scheduled_at`.
- **Service layer:** `appointment_service.list_today_for_doctor(doctor_id)`.
- **Expected response:** Agenda view, calls out how many are still unconfirmed.
- **Example:** "what's on my schedule today."

#### `weekly_appointments`
- **Purpose:** Current (or offset) week's schedule, for planning.
- **Inputs:** `week_offset` (int, default 0, range −4..4).
- **Outputs:** `items[]` grouped by day + `summary: {confirmed, pending, cancelled}`.
- **Permissions:** doctor; self-scoped.
- **DB queries:** `SELECT ... FROM appointments WHERE doctor_id=:self AND scheduled_at BETWEEN :week_start AND :week_end ORDER BY scheduled_at` (`ix_appointments_doctor_id_scheduled_at`).
- **Service layer:** `appointment_service.list_week_for_doctor(doctor_id, week_offset)`.
- **Expected response:** Day-by-day breakdown.
- **Example:** "how busy am I next week."

#### `monthly_appointments`
- **Purpose:** Month-level volume/calendar view.
- **Inputs:** `month?` (1–12), `year?` — default current.
- **Outputs:** `{total, by_status: {...}, by_day: [{date, count}]}`.
- **Permissions:** doctor; self-scoped.
- **DB queries:** same table, month-bounded date range, `COUNT(*) GROUP BY day, status`.
- **Service layer:** `appointment_service.list_month_for_doctor(doctor_id, month, year)`.
- **Expected response:** Summary stats, offers to drill into a specific day.
- **Example:** "how many patients did I see last month."

#### `patient_history`
- **Purpose:** Full clinical history for one of the doctor's own patients.
- **Inputs:** `patient_id` (uuid, required).
- **Outputs:** `items[]: {record_id, date, visit_reason, diagnoses: [...], prescriptions: [...], notes}`.
- **Permissions:** doctor; **ownership check** — service verifies the doctor has at least one `appointments` or `medical_records` row with this patient before returning anything; rejected with `PermissionDeniedError` otherwise.
- **Validation:** `patient_id` must exist.
- **DB queries:** `SELECT ... FROM medical_records JOIN diagnoses JOIN prescriptions WHERE patient_id=:pid AND doctor_id=:self ORDER BY created_at DESC`; plus `INSERT INTO audit_logs`.
- **Service layer:** `medical_record_service.get_patient_history(doctor_id, patient_id)`.
- **Expected response:** Chronological clinical summary; states this view is limited to the doctor's own encounters with the patient.
- **Example:** "pull up John Doe's history before this visit."

#### `patient_vitals`
- **Purpose:** Latest/trending vitals for a patient under the doctor's care.
- **Inputs:** `patient_id` (required), `metric_type?`, `range_days` (default 90).
- **Outputs:** `{latest: {...}, trend_points: [...]}`.
- **Permissions:** doctor; ownership-checked like `patient_history`.
- **DB queries:** `SELECT ... FROM health_metrics WHERE patient_id=:pid [AND metric_type=:t] AND recorded_at >= now()-range ORDER BY recorded_at`.
- **Service layer:** `patient_service.get_vitals_for_doctor(doctor_id, patient_id, filters)`.
- **Expected response:** Clinical-style readout; flags out-of-range values as "worth reviewing," never as a diagnosis.
- **Example:** "what's this patient's blood pressure trend."

#### `patient_reports`
- **Purpose:** Lab/imaging reports for a patient, for pre-visit review.
- **Inputs:** `patient_id` (required), `report_type?`, `limit`.
- **Outputs:** `items[]` (same shape as the patient-facing `reports` tool) + `ordered_by`.
- **Permissions:** doctor; ownership-checked.
- **DB queries:** `SELECT ... FROM medical_reports JOIN files WHERE patient_id=:pid ORDER BY report_date DESC`.
- **Service layer:** `medical_record_service.list_reports_for_doctor(doctor_id, patient_id, filters)`.
- **Expected response:** List with links; flags any report newer than the patient's last visit.
- **Example:** "any new lab reports for this patient since last time."

#### `prescriptions` (doctor) — **read + write**
- **Purpose:** View a patient's prescriptions, or issue a new one for the current encounter.
- **Inputs (write):** `patient_id`, `medical_record_id` (required), `diagnosis_id?`, `medicines: [{name, dosage, frequency, duration_days}]` (1–20 items), `notes?`.
- **Outputs:** `{prescription_id, created_at, medicines: [...]}`.
- **Permissions:** doctor; `medical_record_id` must belong to this doctor+patient encounter.
- **Validation:** ≥1 medicine; `duration_days > 0` (mirrors the `prescription_items` `CHECK` constraint); `dosage`/`frequency` non-empty.
- **DB queries (write):** `INSERT INTO prescriptions` (header) + `INSERT INTO prescription_items` (lines). **(read):** as patient tool #`prescriptions`, doctor-scoped.
- **Service layer:** `medical_record_service.create_prescription(doctor_id, patient_id, ...)` / `list_prescriptions_for_doctor(...)`.
- **Expected response:** Restates each medicine/dosage back to the doctor as a confirmation before committing.
- **Example:** "prescribe amoxicillin 500mg three times a day for 7 days" → doctor confirms → `create_prescription(...)`.

#### `diagnosis` — **read + write**
- **Purpose:** View diagnosis history, or record a new diagnosis for the current encounter.
- **Inputs (write):** `patient_id`, `medical_record_id` (required), `diagnosis_name` (required), `diagnosis_code?` (ICD-10), `status` (enum: `active`/`resolved`/`chronic`), `notes?`.
- **Outputs:** `{diagnosis_id, diagnosis_name, diagnosis_code, status, diagnosed_date}`.
- **Permissions:** doctor; `medical_record_id` ownership-checked.
- **Validation:** `diagnosis_name` required; `diagnosis_code` checked against ICD-10 pattern if supplied; `status` must be a valid enum.
- **DB queries:** `INSERT INTO diagnoses (medical_record_id, ...)`; read via `SELECT ... FROM diagnoses JOIN medical_records WHERE patient_id=:pid ORDER BY diagnosed_date DESC` (`ix_diagnoses_diagnosis_code` for code lookups).
- **Service layer:** `medical_record_service.add_diagnosis(...)` / `list_diagnoses_for_patient(doctor_id, patient_id)`.
- **Expected response:** Confirms the diagnosis, links it to the current visit.
- **Example:** "record a diagnosis of type 2 diabetes, chronic."

#### `surgeries` (doctor) — **read + write**
- **Purpose:** View or log a patient's surgical history.
- **Inputs (write):** `patient_id`, `procedure_name` (required), `surgery_date` (required), `notes?`, `file_id?`.
- **Outputs:** `{surgery_id, procedure_name, surgery_date}`.
- **Permissions:** doctor; ownership-checked.
- **Validation:** `surgery_date <= today`; `procedure_name` required.
- **DB queries:** `INSERT INTO surgery_history(patient_id, doctor_id, procedure_name, surgery_date, notes, file_id)`; read as patient tool #`surgery_history`, doctor-scoped.
- **Service layer:** `medical_record_service.add_surgery_record(...)` / `list_surgeries_for_doctor(doctor_id, patient_id)`.
- **Expected response:** Confirms the record was added.
- **Example:** "log an appendectomy for this patient dated last Friday."

#### `follow_up` — **read + write**
- **Purpose:** Schedule a follow-up linked to the current encounter, or list a patient's pending follow-ups.
- **Inputs (write):** `patient_id`, `parent_appointment_id` (required, must belong to this doctor+patient), `scheduled_at` (required), `reason?`.
- **Outputs:** `{appointment_id, scheduled_at, status: "confirmed", follow_up_of: parent_appointment_id}`.
- **Permissions:** doctor; `parent_appointment_id` ownership-checked.
- **Validation:** `scheduled_at` in the future; parent appointment must exist and belong to doctor+patient; slot availability checked like `book_appointment`.
- **DB queries:** `SELECT appointments` (parent check) + `doctor_availability` (slot check); `INSERT INTO appointments (appointment_type='follow_up', parent_appointment_id=:parent, status='confirmed')`.
- **Service layer:** `appointment_service.schedule_follow_up(doctor_id, patient_id, parent_appointment_id, scheduled_at, reason)`.
- **Expected response:** Confirms the follow-up, notes it's pre-confirmed since doctor-initiated.
- **Example:** "schedule this patient for a follow-up in two weeks."

---

## 4. Admin Tools

#### `clinic_overview`
- **Purpose:** Dashboard snapshot — headline counts + today's activity.
- **Inputs:** `hospital_id?` (multi-branch).
- **Outputs:** `{total_patients, total_doctors, appointments_today, pending_confirmations, hospital_name}`.
- **Permissions:** admin only.
- **DB queries:** parallel `COUNT(*)` over `users`(role), `appointments`(today), `doctor_profiles`, `patient_profiles` — a materialized view is recommended here per `DATABASE_DESIGN.md` §10 rather than live aggregation on every call.
- **Service layer:** `admin_service.get_clinic_overview(hospital_id)`, cached in Redis with a short TTL.
- **Expected response:** Dashboard-style summary.
- **Example:** "give me today's clinic snapshot."

#### `total_patients`
- **Purpose:** Patient headcount, optionally broken down.
- **Inputs:** `breakdown_by?` (enum: `none`/`status`/`gender`/`blood_group`/`month`), `from_date?`, `to_date?`.
- **Outputs:** `{total, breakdown: [{key, count}]}`.
- **Permissions:** admin only.
- **DB queries:** `SELECT COUNT(*) FROM patient_profiles JOIN users [GROUP BY dimension]`.
- **Service layer:** `admin_service.get_patient_count(breakdown_by, range)`.
- **Expected response:** Total + short breakdown table.
- **Example:** "how many patients are registered."

#### `total_doctors`
- **Purpose:** Doctor headcount, optionally broken down.
- **Inputs:** `breakdown_by?` (enum: `none`/`specialization`/`hospital`/`status`).
- **Outputs:** `{total, breakdown: [{key, count}]}`.
- **Permissions:** admin only.
- **DB queries:** `SELECT COUNT(*) FROM doctor_profiles JOIN users [GROUP BY dimension]` (`ix_doctor_profiles_specialization`).
- **Service layer:** `admin_service.get_doctor_count(breakdown_by)`.
- **Expected response:** Total + breakdown.
- **Example:** "how many cardiologists do we have."

#### `appointments` (admin)
- **Purpose:** Cross-hospital appointment search — the unscoped oversight equivalent of the patient/doctor tools.
- **Inputs:** `doctor_id?`, `patient_id?`, `status?`, `from_date?`, `to_date?`, `page`/`page_size`.
- **Outputs:** `items[]: {appointment_id, patient_name, doctor_name, scheduled_at, status}`, `total`.
- **Permissions:** admin only — deliberately not ownership-scoped.
- **Validation:** date range capped (e.g. ≤1 year/query); every call audit-logged since it's cross-patient PHI access.
- **DB queries:** `SELECT ... FROM appointments JOIN doctor_profiles JOIN patient_profiles [WHERE filters] ORDER BY scheduled_at DESC`.
- **Service layer:** `appointment_service.admin_search(filters)`, each call writing `audit_logs(entity_type='appointment', action='admin_query')`.
- **Expected response:** Filtered table; if `patient_id` is set, note that the lookup has been logged.
- **Example:** "show me all cancelled appointments last week."

#### `analytics`
- **Purpose:** Operational analytics for charts (volume, no-show rate, average fee, etc.).
- **Inputs:** `metric` (enum, closed set — never arbitrary), `granularity` (`day`/`week`/`month`), `from_date`, `to_date`.
- **Outputs:** `{metric, points: [{period, value}]}`.
- **Permissions:** admin only.
- **Validation:** `metric` restricted to a supported enum (prevents arbitrary aggregation requests); date range bounded.
- **DB queries:** aggregate queries over `appointments` (+ `doctor_profiles.consultation_fee` for revenue-style metrics); a materialized view is recommended (`DATABASE_DESIGN.md` §10) instead of live aggregation.
- **Service layer:** `analytics_service.get_metric_series(metric, granularity, range)`.
- **Expected response:** Trend narrative; UI renders the chart.
- **Example:** "show appointment volume trend for the last quarter."

#### `doctor_statistics`
- **Purpose:** Per-doctor performance (completed count, cancellation rate) for one or all doctors.
- **Inputs:** `doctor_id?` (all if omitted), `from_date?`, `to_date?`, `sort_by?`.
- **Outputs:** `items[]: {doctor_id, full_name, appointments_completed, cancellation_rate}`.
- **Permissions:** admin only.
- **DB queries:** `SELECT doctor_id, COUNT(*)/AVG(...) FROM appointments GROUP BY doctor_id [HAVING doctor_id=:id]`.
- **Service layer:** `admin_service.get_doctor_statistics(doctor_id, range, sort_by)`.
- **Expected response:** Ranked table or single-doctor scorecard.
- **Example:** "which doctor has the most completed appointments this month."

#### `patient_statistics`
- **Purpose:** Aggregate demographic/utilization statistics — **counts only, never row-level PHI**.
- **Inputs:** `dimension` (enum: `age_group`/`gender`/`blood_group`/`top_diagnoses`), `from_date?`, `to_date?`.
- **Outputs:** `{dimension, breakdown: [{key, count, percentage}]}`.
- **Permissions:** admin only; the tool contract itself excludes patient names/ids from the response shape, keeping it distinct from the `appointments`/`patient_history` oversight tools.
- **Validation:** `dimension` restricted to enum; `top_diagnoses` capped at 20 rows (`ix_diagnoses_diagnosis_code`).
- **DB queries:** `SELECT dimension, COUNT(*) FROM patient_profiles [JOIN diagnoses for top_diagnoses] GROUP BY dimension`.
- **Service layer:** `analytics_service.get_patient_statistics(dimension, range)`.
- **Expected response:** Aggregated/anonymized stats.
- **Example:** "what are the top 5 diagnoses this quarter."

#### `system_activity`
- **Purpose:** Operational activity feed (logins, registrations, failed logins) — monitoring, not compliance.
- **Inputs:** `activity_type?`, `user_id?`, `from_date?`, `to_date?`, `limit` (default 50).
- **Outputs:** `items[]: {timestamp, user_name, activity_type, ip_address, detail}`.
- **Permissions:** admin only.
- **DB queries:** `SELECT ... FROM user_activity_logs JOIN users [WHERE filters] ORDER BY created_at DESC`.
- **Service layer:** `admin_service.get_system_activity(filters)` → `user_activity_log_repository`.
- **Expected response:** Recent-activity feed; flags anomalies like repeated failed logins.
- **Example:** "any suspicious login activity today."

#### `audit_logs`
- **Purpose:** Query the compliance PHI access/mutation trail — distinct from `system_activity`.
- **Inputs:** `entity_type?` (enum), `entity_id?`, `user_id?`, `from_date?`, `to_date?`, `page`/`page_size`.
- **Outputs:** `items[]: {log_id, actor_name, action, entity_type, entity_id, before_data?, after_data?, timestamp}`.
- **Permissions:** admin only; access to this tool is itself meta-audited.
- **Validation:** at least one filter required (`entity_type`+`entity_id`, or `user_id`, or a bounded date range) to prevent unbounded scans; `page_size` capped low (≤25) given payload sensitivity.
- **DB queries:** `SELECT ... FROM audit_logs WHERE [entity_type=:t AND entity_id=:id] OR [user_id=:u] ORDER BY created_at DESC` (`ix_audit_logs_entity_type_entity_id`, `ix_audit_logs_user_id_created_at`).
- **Service layer:** `audit_service.query_audit_logs(filters)`.
- **Expected response:** Compliance-style trail; `before_data`/`after_data` summarized in plain language rather than dumping raw JSONB.
- **Example:** "who last edited patient #4021's diagnosis."

---

## 5. Recommended Additional Tools

The 31 tools above cover the requested list. These fill gaps the requested set leaves open — grouped by who'd use them and why they matter.

### Patient-facing
| Tool | Purpose | Why it's needed |
|---|---|---|
| `cancel_appointment` / `reschedule_appointment` | Cancel or move a self-owned appointment. | `book_appointment` exists but there's no counterpart — patients will ask for this immediately. Same validation shape as booking. |
| `check_doctor_availability` | Show a doctor's open slots before booking. | Without it, `book_appointment` becomes trial-and-error against the `uq_appointments_doctor_slot` constraint. Natural pairing, should be called automatically before every booking attempt. |
| `update_contact_info` | Self-service edit of phone/address only. | Lets the assistant handle a common low-risk request without a write tool that touches clinical fields. |
| `get_notifications` / `mark_notification_read` | Surface `notifications` (appointment reminders, confirmations) in-chat. | The table already exists (`notifications`) but isn't exposed to the assistant. |
| `request_prescription_refill` | Creates a refill *request* (notification to the doctor), not a direct new prescription. | Keeps prescribing authority with the doctor while still letting the assistant handle the common "can I get a refill" ask. |
| `symptom_triage_guidance` | Maps free-text symptoms to a specialty suggestion + urgency flag, from a rules table — never a diagnosis. | The most common thing patients will actually type ("I have chest pain and a fever") isn't covered by any tool above; this routes them to `search_specialty`/`book_appointment` or to `emergency_redirect`, explicitly guardrailed against diagnostic language. |

### Doctor-facing
| Tool | Purpose | Why it's needed |
|---|---|---|
| `update_appointment_status` | Accept / reject / mark completed / no-show. | Doctors can *view* their queue (today/weekly/monthly) but have no tool to act on it — this is the missing write counterpart. |
| `manage_availability` | Set/update weekly slots in `doctor_availability`. | Every availability-dependent tool (`check_doctor_availability`, `book_appointment`, `follow_up`) reads this table; nothing lets a doctor maintain it via chat today. |
| `cancel_appointment` (doctor-initiated) | Cancel with a reason, triggers a patient notification. | Distinct from the patient's own cancel tool — different permission and downstream notification. |
| `patient_search` | Search the doctor's own assigned-patient roster by name. | `patient_history`/`patient_vitals`/etc. all require a `patient_id` the doctor has to already know; this is how they find it, scoped to patients they actually have a relationship with. |

### Admin-facing
| Tool | Purpose | Why it's needed |
|---|---|---|
| `manage_doctor_account` | Create / deactivate / reassign a doctor's hospital branch. | High-risk write — should require an explicit re-confirmation step in the conversation (not a single-turn action) given it affects login access. |
| `manage_hospital_info` | Update `hospital_information` (hours, address, branch metadata). | Referenced constantly by other tools (`list_doctors`, `clinic_overview`) but has no maintenance path. |
| `export_report` | Generate a CSV/PDF from an `analytics`/`*_statistics` query for download. | Admins routinely need to hand a number to someone else — the chat window isn't the end destination for this data. |
| `broadcast_notification` | Send an announcement to all patients/doctors (or a filtered segment). | Large blast radius — should never be auto-triggered by the LLM without the admin explicitly re-confirming the recipient count and message right before sending. |

### Cross-cutting / all roles
| Tool | Purpose | Why it's needed |
|---|---|---|
| `get_faq` | The hospital-hours/general-info answers currently hardcoded in `backend/routes/chatbot.py`'s `FAQ_RULES`. | Formalizing this as a callable tool lets the LLM mix FAQ answers with live data in one reply, instead of FAQ matching living as a separate pre-LLM branch that the model can't compose with anything else. |
| `get_my_profile` | Read-only self profile view, any role. | Profile *viewing* and profile *editing* are different risk levels and belong in separate tools; nothing above exposes even the read path. |
| `escalate_to_human` | Hand off to hospital staff/support with a conversation summary. | Every assistant needs an explicit off-ramp for out-of-scope requests, repeated tool failures, or a frustrated user — without it the LLM will otherwise try to answer from general knowledge, which is exactly what the PHI-scoping guardrail in `ARCHITECTURE.md` §7 is meant to prevent. |
| `emergency_redirect` | Zero-argument, deterministic (non-LLM-generated) safety response with emergency contact info. | Deliberately bypasses the DB/service layer entirely — it's a guardrail the system prompt instructs the model to invoke the instant it detects emergency or self-harm language, so the reply text is never left to generation. |

---

## 6. Tool Registry Summary

| Tool | Role | Read/Write | Service |
|---|---|---|---|
| `list_doctors` | patient | R | `doctor_service` |
| `search_doctors` | patient | R | `doctor_service` |
| `search_specialty` | patient | R | `doctor_service` |
| `upcoming_appointments` | patient | R | `appointment_service` |
| `completed_appointments` | patient | R | `appointment_service` |
| `appointment_history` | patient | R | `appointment_service` |
| `health_summary` | patient | R | `patient_service` |
| `health_trends` | patient | R | `patient_service` |
| `prescriptions` | patient | R | `medical_record_service` |
| `reports` | patient | R | `medical_record_service`, `file_service` |
| `surgery_history` | patient | R | `medical_record_service` |
| `book_appointment` | patient | **W** | `appointment_service` |
| `today_appointments` | doctor | R | `appointment_service` |
| `weekly_appointments` | doctor | R | `appointment_service` |
| `monthly_appointments` | doctor | R | `appointment_service` |
| `patient_history` | doctor | R | `medical_record_service` |
| `patient_vitals` | doctor | R | `patient_service` |
| `patient_reports` | doctor | R | `medical_record_service` |
| `prescriptions` (doctor) | doctor | R/**W** | `medical_record_service` |
| `diagnosis` | doctor | R/**W** | `medical_record_service` |
| `surgeries` | doctor | R/**W** | `medical_record_service` |
| `follow_up` | doctor | R/**W** | `appointment_service` |
| `clinic_overview` | admin | R | `admin_service` |
| `total_patients` | admin | R | `admin_service` |
| `total_doctors` | admin | R | `admin_service` |
| `appointments` (admin) | admin | R | `appointment_service` |
| `analytics` | admin | R | `analytics_service` |
| `doctor_statistics` | admin | R | `admin_service` |
| `patient_statistics` | admin | R | `analytics_service` |
| `system_activity` | admin | R | `admin_service` |
| `audit_logs` | admin | R | `audit_service` |

Write tools are the smallest, highest-scrutiny subset — every one of them requires an LLM-issued confirmation restatement before the call, and each is individually rate-limited beyond the base per-user chatbot quota.

---

## 7. Cross-Cutting Guardrails (applies to the whole tool set)

- **No diagnosis/dosing generation**: any tool that surfaces clinical data (`health_summary`, `prescriptions`, `diagnosis`) returns only what's stored; the system prompt forbids the model from inferring a diagnosis, adjusting a dosage, or contradicting what's on record.
- **Context scoping reused, not reimplemented**: the "which records can this user see" logic lives once in each service method (shared with the REST API per `ARCHITECTURE.md` §7) — no tool handler runs its own parallel authorization check.
- **Fail closed on ambiguity**: if a tool's ownership check can't confirm the relationship (e.g. `patient_history` for a patient the doctor has never seen), the tool returns a permission error, not a partial result.
- **Every write is confirmed, never silently chained**: the orchestration layer requires a user-visible confirmation turn between "I will book/prescribe/diagnose X" and the actual tool call — protects against a single ambiguous or injected instruction causing an irreversible clinical action.
- **Tool usage is itself telemetry**: logging which tools get called, how often they error, and how often the LLM picks the wrong tool for a phrasing is what makes future refinement possible — treat the tool-call log as a product signal, not just an audit artifact.
