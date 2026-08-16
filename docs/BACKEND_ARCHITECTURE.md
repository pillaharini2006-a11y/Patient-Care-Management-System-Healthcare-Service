# SmartCare Backend — Complete Architecture

**Status:** Delivered — all 22 modules complete. This document's layer-by-layer
descriptions (API hierarchy, middleware, auth, authorization, repositories,
services, routers, schemas, models, exceptions, validation) apply unchanged
to every module built after it, including 12–20; only the database engine
changed (see below). The Folder Structure section (§1) is illustrative of
the pattern, not an exhaustive file listing — see the [README](../README.md)
for the actual current tree, which includes medical records, prescriptions,
health metrics, reports, analytics, notifications, the AI assistant, file
upload, and dashboard modules this section predates.
**Companions:** [ARCHITECTURE.md](ARCHITECTURE.md) (system-wide) · [AI_ASSISTANT_ARCHITECTURE.md](AI_ASSISTANT_ARCHITECTURE.md) (assistant-specific)
**Stack:** FastAPI · SQLAlchemy 2.0 · **MySQL** (originally PostgreSQL — see `ARCHITECTURE.md`'s migration note) · JWT · RBAC · Repository Pattern · Service Layer · Dependency Injection

This document is the single reference for backend structure. Every other domain concern (frontend, AI assistant internals, deployment) defers to it for how the backend itself is organized.

---

## 0. Layered Overview

```mermaid
flowchart TB
    CLIENT["Client (Streamlit / any HTTP caller)"]

    subgraph MW["Middleware Stack"]
        M1[RequestID] --> M2[CORS] --> M3[Logging] --> M4[AuthN — JWT decode] --> M5[RateLimit]
    end

    subgraph ROUTER["Router Layer — app/api/v1/endpoints/*"]
        RT["Thin controllers.<br/>Depends(): db session, current_user, role guard.<br/>No business logic. No SQLAlchemy imports."]
    end

    subgraph SVC["Service Layer — app/services/*"]
        SV["Business rules, orchestration, authorization<br/>(ownership checks), domain exceptions."]
    end

    subgraph REPO["Repository Layer — app/repositories/*"]
        RP["Pure data access. CRUD + domain queries.<br/>No business rules."]
    end

    subgraph MODEL["Models — app/models/*"]
        MD["SQLAlchemy 2.0 declarative, Mapped[...]"]
    end

    DB[("MySQL")]
    SCHEMA["Schemas — app/schemas/*<br/>(Pydantic DTOs at every boundary)"]

    CLIENT -->|HTTPS + JWT| M1
    M5 --> RT
    RT <-.->|request/response DTOs| SCHEMA
    RT -->|Depends injection| SV
    SV <-.->|DTOs in/out| SCHEMA
    SV -->|Depends injection| RP
    RP --> MD --> DB
```

**Dependency direction is strictly one-way**: Router → Service → Repository → Model → DB. No layer imports "downward-to-upward" (a repository never imports a service; a service never imports FastAPI's `Request`). This is what keeps each layer independently testable and swappable.

---

## 1. Folder Structure

```
backend/
├── app/
│   ├── main.py                        # create_app() factory: registers middleware, exception handlers, routers
│   ├── core/
│   │   ├── config.py                  # Settings (Pydantic BaseSettings) — §12
│   │   ├── security.py                # JWT encode/decode, password hashing — §4, §11
│   │   ├── logging.py                 # structured logging setup — §13
│   │   ├── exceptions.py              # domain exception hierarchy — §14
│   │   └── constants.py
│   ├── db/
│   │   ├── base.py                    # SQLAlchemy declarative Base
│   │   ├── session.py                 # engine, sessionmaker, get_db dependency
│   │   └── init_db.py                 # bootstrap admin, seed data
│   ├── models/                        # one file per aggregate — §10
│   │   ├── user.py
│   │   ├── doctor.py
│   │   ├── patient.py
│   │   ├── appointment.py
│   │   ├── medical_record.py
│   │   ├── chat.py
│   │   └── audit_log.py
│   ├── schemas/                       # Pydantic v2 DTOs — §9
│   │   ├── auth.py
│   │   ├── user.py
│   │   ├── doctor.py
│   │   ├── patient.py
│   │   ├── appointment.py
│   │   ├── medical_record.py
│   │   ├── chat.py
│   │   └── common.py                  # pagination envelope, error envelope
│   ├── repositories/                  # data access, no business logic — §6
│   │   ├── base.py                    # generic CRUD repository (Protocol + impl)
│   │   ├── user_repository.py
│   │   ├── doctor_repository.py
│   │   ├── patient_repository.py
│   │   ├── appointment_repository.py
│   │   ├── medical_record_repository.py
│   │   ├── chat_repository.py
│   │   └── audit_log_repository.py
│   ├── services/                      # business logic, orchestration — §7
│   │   ├── auth_service.py
│   │   ├── user_service.py
│   │   ├── doctor_service.py
│   │   ├── patient_service.py
│   │   ├── appointment_service.py
│   │   ├── medical_record_service.py
│   │   ├── audit_service.py
│   │   └── file_service.py
│   ├── api/
│   │   └── v1/
│   │       ├── router.py              # aggregates all domain routers — §2
│   │       ├── deps.py                # get_db, get_current_user, require_role — DI wiring
│   │       └── endpoints/             # thin controllers — §8
│   │           ├── auth.py
│   │           ├── admin.py
│   │           ├── doctors.py
│   │           ├── patients.py
│   │           ├── appointments.py
│   │           ├── medical_records.py
│   │           └── files.py
│   ├── middleware/                    # §3
│   │   ├── request_id.py
│   │   ├── logging_middleware.py
│   │   └── rate_limit.py
│   └── utils/                         # §11
│       ├── pagination.py
│       ├── datetime_utils.py
│       ├── file_storage.py
│       └── response_envelope.py
├── alembic/versions/                  # schema migrations, no create_all() in prod
├── tests/{unit,integration}/
├── requirements/{base,dev,prod}.txt
└── Dockerfile
```

> This supersedes the flat `backend/*.py` prototype (`models.py`, `schemas.py`, `auth.py`, `crud.py`) by splitting each into per-domain modules under the layers above — mechanical migration, no schema change.

---

## 2. API Hierarchy

```mermaid
flowchart TB
    ROOT["/api/v1"] --> AUTH["/auth<br/>login · refresh · logout"]
    ROOT --> ADMIN["/admin<br/>users · stats · audit-log"]
    ROOT --> DOCTORS["/doctors<br/>directory · profile"]
    ROOT --> PATIENTS["/patients<br/>profile · self-service"]
    ROOT --> APPT["/appointments<br/>book · list · cancel · status"]
    ROOT --> REC["/medical-records<br/>create · list · detail"]
    ROOT --> FILES["/files/{id}<br/>authenticated download"]
    ROOT --> CHAT["/chatbot/message<br/>(see AI_ASSISTANT_ARCHITECTURE.md)"]
```

- **Versioning**: all routes under `/api/v1/...`; a breaking change ships as `/api/v2` rather than mutating v1's contract. Additive changes (new optional field, new endpoint) stay in v1.
- **Resource-oriented paths**: nested resources reflect ownership, e.g. `/patients/{id}/medical-records`, not flat query-string filtering for hierarchical relationships.
- **Conventions**: `POST` → `201`, `DELETE` → `204`, conflict (double-booked slot) → `409`, validation → `422` (FastAPI/Pydantic default, reshaped per §14).
- **Pagination envelope** (via `utils/pagination.py` + `schemas/common.py`): `{ "items": [...], "total": N, "limit": .., "offset": .. }` — identical shape on every list endpoint.
- **Router aggregation**: each `endpoints/*.py` module exports an `APIRouter`; `api/v1/router.py` includes all of them with their `prefix`/`tags`; `main.py` mounts the single aggregated router once.

---

## 3. Middleware

```mermaid
flowchart LR
    REQ["Incoming Request"] --> RID["RequestID<br/>generate/propagate X-Request-ID"]
    RID --> CORS["CORS<br/>explicit origin allow-list"]
    CORS --> LOGM["Logging<br/>start timer, log method+path+request_id"]
    LOGM --> AUTHM["AuthN<br/>decode JWT if present → request.state.user"]
    AUTHM --> RL["RateLimit<br/>per-user/IP quota check (Redis)"]
    RL --> HANDLER["Route Handler"]
    HANDLER --> EXC["Exception Handlers<br/>(registered, not middleware — §14)"]
    EXC --> RESP["Response"]
    RESP --> LOGM2["Logging: end timer, status, duration"]
```

- Middleware order matters: `RequestID` first (everything downstream needs it for correlation), `CORS` early (preflight short-circuits before auth work), `AuthN` before `RateLimit` (limits can be tiered by authenticated role, not just IP).
- **AuthN middleware only decodes and attaches** the JWT payload (`user_id`, `role`) to `request.state` — it does **not** enforce anything. Enforcement (401 if missing, 403 if wrong role) happens in `api/v1/deps.py` dependencies, so unauthenticated public endpoints (e.g. `/auth/login`) aren't forced through a hard failure at the middleware layer.
- Each middleware is a small, independently testable class/function registered in `main.py`'s `create_app()` — no middleware reaches into the DB directly.

---

## 4. Authentication

```mermaid
sequenceDiagram
    actor U as Client
    participant EP as /auth/login
    participant SVC as AuthService
    participant REPO as UserRepository
    participant SEC as core/security.py
    participant RD as Redis

    U->>EP: POST {username, password}
    EP->>SVC: authenticate(username, password)
    SVC->>REPO: get_by_username(username)
    REPO-->>SVC: User (hashed_password)
    SVC->>SEC: verify_password(plain, hashed)
    SEC-->>SVC: match
    SVC->>SEC: create_access_token(sub, role, jti)
    SVC->>SEC: create_refresh_token(sub, jti)
    SVC->>RD: store refresh token (revocable, TTL)
    SVC-->>EP: Token DTO
    EP-->>U: {access_token, refresh_token, role}

    Note over U,EP: Subsequent requests
    U->>EP: Any protected request, Authorization: Bearer <access>
    EP->>SEC: decode_token(access)
    SEC-->>EP: {sub, role, jti, exp} or raise Unauthorized
```

- **Password storage**: bcrypt via Passlib `CryptContext` (`core/security.py`) — unchanged from the current prototype.
- **Access token**: short-lived (15–30 min), signed HS256, claims `sub` (user id), `role`, `jti`, `exp`, `iat`.
- **Refresh token**: longer-lived (7 days), tracked server-side in Redis keyed by `jti` so it can be individually revoked (logout, password reset, admin deactivation) without invalidating every session.
- **Revocation**: a Redis denylist keyed by `jti` with TTL = remaining token life; `AuthService.logout()` and `AuthService.force_logout(user_id)` both write to it; the AuthN middleware/dependency checks the denylist on every decode.
- **Refresh flow**: `/auth/refresh` exchanges a valid, non-revoked refresh token for a new access token (and rotates the refresh token — old one denylisted, new one issued) — standard rotation to limit replay window.

---

## 5. Authorization

Two layers, both required — neither is sufficient alone:

```mermaid
flowchart TD
    REQ["Request with valid JWT"] --> L1{"Layer 1 — Route-level RBAC<br/>require_role(*roles) dependency"}
    L1 -->|role not in allow-list| D1["403 — role not permitted for this endpoint"]
    L1 -->|role allowed| L2{"Layer 2 — Service-level ownership<br/>e.g. appointment.doctor_id == current_user.doctor_profile.id"}
    L2 -->|object not owned by caller| D2["403/404 — not this user's resource"]
    L2 -->|owned or caller is admin| OK["Proceed — service executes"]
```

- **Layer 1 (`require_role`)**: a FastAPI dependency in `api/v1/deps.py`, applied per-router or per-endpoint — coarse-grained, answers "can this role ever call this endpoint."
- **Layer 2 (object-level)**: lives in the **service layer**, not the router — answers "does this specific object belong to this specific caller." This is the layer that stops a doctor from fetching another doctor's patient by guessing an ID, since Layer 1 alone would pass (both are doctors).
- **Role re-validation freshness**: `role` is a JWT claim, not a permanent trust boundary — `get_current_user` (in `deps.py`) re-checks `is_active` against the DB on every request (not the JWT claim alone), so a deactivated account is rejected immediately rather than waiting for token expiry.
- **Permission matrix** (representative, not exhaustive):

| Resource | Admin | Doctor | Patient |
|---|---|---|---|
| `users` (list/deactivate) | full | — | — |
| `doctors` directory | full | read own profile, update own profile | read (public directory) |
| `appointments` | read all | read/update own (as doctor) | create own, read/cancel own |
| `medical_records` | read all (audit) | create/read own patients' | read own only |
| `audit_log` | full | — | — |

---

## 6. Repositories

**Pattern**: one repository per aggregate root, each implementing a small `Protocol` (interface) so services depend on an abstraction, not a concrete SQLAlchemy class — enables mocking repositories in service unit tests without a real DB.

```mermaid
flowchart LR
    subgraph Protocol["Repository Protocol (interface)"]
        P1[get_by_id]
        P2[list / list_filtered]
        P3[create]
        P4[update]
        P5[delete / soft_delete]
    end
    Protocol -.implements.-> IMPL["SQLAlchemyXRepository<br/>(concrete, injected via Depends)"]
    IMPL --> SESSION["Session (per-request, from get_db)"]
```

| Repository | Owns | Domain-specific queries beyond CRUD |
|---|---|---|
| `UserRepository` | `User` | `get_by_username`, `get_by_email`, `list_by_role` |
| `DoctorRepository` | `DoctorProfile` | `list_by_specialization`, `get_by_user_id` |
| `PatientRepository` | `PatientProfile` | `get_by_user_id`, `list_for_doctor` (via appointment/record join) |
| `AppointmentRepository` | `Appointment` | `list_by_patient`, `list_by_doctor`, `exists_conflicting_slot(doctor_id, datetime)` |
| `MedicalRecordRepository` | `MedicalRecord` | `list_by_patient`, `list_by_doctor` |
| `ChatRepository` | `ChatConversation`, `ChatMessage` | `get_or_create_conversation(user_id)`, `append_message`, `windowed_history` |
| `AuditLogRepository` | `AuditLog` | `query(filters)`, append-only `record(...)` |

- **No business rules here.** `exists_conflicting_slot` is a *query*, not a decision — the service decides what to do if it returns `True` (reject vs. suggest alternate time).
- **Returns ORM models, not DTOs.** Conversion to Pydantic schemas happens in the service layer (§7/§9), keeping the repository ignorant of the API contract.
- **Injected via `Depends()`** in `api/v1/deps.py`, one factory per repository, each depending on `get_db` — this is the DI composition root for the data-access layer.

---

## 7. Services

**Pattern**: one service per domain, holding all business logic; injected with the repositories it needs (constructor or `Depends()` chain), never a raw `Session` unless it needs a transaction spanning multiple repositories.

| Service | Responsibilities |
|---|---|
| `AuthService` | credential verification, token issuance/rotation/revocation |
| `UserService` | user CRUD (admin-driven), activation/deactivation, role assignment |
| `DoctorService` | doctor directory, profile updates, "my patients" derivation |
| `PatientService` | patient profile self-service, admin patient lookups |
| `AppointmentService` | booking rules (availability + conflict check via repository, business decision to reject/allow), status transitions (`scheduled → confirmed → checked_in → completed`, with `cancelled`/`no_show`/`rescheduled` side-exits — see Module 11's `_DOCTOR_ALLOWED_TRANSITIONS`), ownership checks |
| `MedicalRecordService` | record creation (doctor-authored only, patient must be doctor's patient), role-aware read (doctor sees internal notes, patient sees trimmed view) |
| `FileService` | upload validation (size/MIME/content-sniff), storage backend abstraction, authorized download |
| `AuditService` | writes to `AuditLogRepository` on every PHI read/write; queried by admin |

```mermaid
flowchart TB
    RT["Router"] -->|Depends| SV["Service instance<br/>(constructed per-request)"]
    SV -->|Depends, injected at construction| R1[Repository A]
    SV -->|Depends, injected at construction| R2[Repository B]
    SV --> RAISE["Raises domain exceptions<br/>(NotFoundError, ConflictError, PermissionDeniedError)"]
    SV --> MAP["Maps ORM → response Schema<br/>(role-aware variant selection)"]
    SV --> AUDIT["Calls AuditService for PHI-touching actions"]
```

- **Object-level authorization lives here** (§5, Layer 2) — e.g. `AppointmentService.cancel(appointment_id, current_user)` loads the appointment via the repository, then checks `appointment.patient.user_id == current_user.id` before calling `repository.update(...)`.
- **Transactions**: a service method that writes across more than one repository (e.g. cancel appointment + write audit entry) commits once, at the service boundary — repositories `flush` but don't `commit`, so the service controls the transaction envelope.
- **No FastAPI imports** — services don't know about `Request`, `Depends`, or HTTP status codes. This is what lets the AI Assistant (`AI_ASSISTANT_ARCHITECTURE.md`) call the exact same services as the REST routers without pulling in HTTP framework concerns.

---

## 8. Routers

**Pattern**: thin controllers. A router endpoint does exactly four things — parse/validate request (via schema), resolve dependencies, call one service method, return a response schema.

```mermaid
flowchart LR
    IN["Request body/query/path"] --> VAL["Pydantic schema validation<br/>(automatic, FastAPI)"]
    VAL --> DEPS["Depends(): get_db → repositories → service<br/>Depends(get_current_user)<br/>Depends(require_role(...))"]
    DEPS --> CALL["one service method call"]
    CALL --> OUT["response_model=SchemaOut<br/>(role-aware selection where needed)"]
```

- **One router file per domain** (`endpoints/appointments.py`, etc.), each an `APIRouter(prefix=..., tags=[...])`, aggregated in `api/v1/router.py`.
- **Never** a SQLAlchemy import, never a raw query, never a business-rule `if` beyond picking which `response_model` to use based on `current_user.role`.
- **Dependency injection chain** is declared, not constructed manually: `def endpoint(svc: AppointmentService = Depends(get_appointment_service), user: User = Depends(get_current_user))` — FastAPI resolves the full graph (`get_appointment_service` itself depends on `get_db` + repository factories) per request, so every request gets fresh, request-scoped instances with no shared mutable state between requests.
- **OpenAPI/Swagger** auto-generated at `/docs`; disabled or auth-gated outside `local`/`staging` (§12).

---

## 9. Schemas

Pydantic v2 DTOs are the **only** objects that cross the router boundary in either direction — ORM models never serialize directly to JSON and request bodies never bind directly to ORM models.

| Category | Examples | Rule |
|---|---|---|
| **Request — Create** | `UserCreate`, `AppointmentCreate`, `MedicalRecordCreate` | Only client-supplied fields; server-derived fields (`id`, `created_at`, `patient_id` when caller *is* the patient) are never accepted from the body |
| **Request — Update** | `PatientProfileUpdate`, `AppointmentStatusUpdate` | Partial — all fields optional, `exclude_unset=True` on apply |
| **Response — Out** | `UserOut`, `AppointmentOut`, `MedicalRecordOut` | `from_attributes = True`; never includes `hashed_password` or other internal-only fields |
| **Response — role-scoped variant** | `MedicalRecordOut` (doctor) vs `MedicalRecordPatientView` (patient) | Same underlying model, different schema selected in the router based on `current_user.role` — enforced server-side, not by the frontend hiding fields |
| **Common** | `PaginatedResponse[T]`, `ErrorEnvelope` | Shared envelope shapes reused across every list/error response |

- Schemas are the natural contract layer for the AI Assistant's tool DTOs too (`AI_ASSISTANT_ARCHITECTURE.md` §3) — the same `AppointmentOut` a REST client receives is what a tool handler returns to the LLM as an observation.
- Enum fields (`Role`, `AppointmentStatus`) are shared between `models/` and `schemas/` via a single source enum module to avoid drift between DB and API representations.

---

## 10. Models

```mermaid
erDiagram
    USER ||--o| DOCTOR_PROFILE : has
    USER ||--o| PATIENT_PROFILE : has
    DOCTOR_PROFILE ||--o{ APPOINTMENT : attends
    PATIENT_PROFILE ||--o{ APPOINTMENT : books
    DOCTOR_PROFILE ||--o{ MEDICAL_RECORD : authors
    PATIENT_PROFILE ||--o{ MEDICAL_RECORD : owns
    USER ||--o{ CHAT_CONVERSATION : starts
    CHAT_CONVERSATION ||--o{ CHAT_MESSAGE : contains
    USER ||--o{ AUDIT_LOG : triggers

    USER {
        int id PK
        string username
        string email
        string hashed_password
        enum role
        bool is_active
        datetime created_at
    }
    APPOINTMENT {
        int id PK
        int patient_id FK
        int doctor_id FK
        datetime appointment_date
        enum status
    }
    MEDICAL_RECORD {
        int id PK
        int patient_id FK
        int doctor_id FK
        string diagnosis
        text prescription
        text notes
    }
```

- **SQLAlchemy 2.0 declarative style** (`Mapped[...]` / `mapped_column()`) — the current prototype's legacy `Column(...)` style migrates mechanically, no schema change required.
- **Conventions** (all tables): `id`, `created_at`, `updated_at`; clinical tables additionally carry `created_by`/`updated_by` for auditability.
- **Soft delete** (`is_active` / `deleted_at`) on `users` and clinical records — medical records are retained, not hard-deleted.
- **Foreign keys**: explicit `ON DELETE` policy; `RESTRICT` on anything referencing `medical_records`/`patient_profiles` — never cascade-delete clinical history.
- **Indexes**: every FK, plus `users.username`, `users.email`, `appointments.appointment_date`, `appointments.doctor_id`.
- **New tables beyond the current prototype**: `ChatConversation`/`ChatMessage` (assistant continuity — see `AI_ASSISTANT_ARCHITECTURE.md` §10) and `AuditLog` (PHI access trail — see §13).

---

## 11. Utilities

Small, stateless, dependency-free helper modules — no business logic, no DB access, safe to unit-test in isolation:

| Module | Purpose |
|---|---|
| `core/security.py` | password hash/verify, JWT encode/decode, token generation |
| `utils/pagination.py` | `limit`/`offset` parsing + validation, envelope builder shared by every list endpoint |
| `utils/datetime_utils.py` | timezone-aware datetime helpers, "is this slot in the future" checks used by appointment validation |
| `utils/file_storage.py` | `StorageBackend` interface (local disk dev / object storage prod), content-sniffing MIME validation |
| `utils/response_envelope.py` | shared success/error envelope shaping, reused by exception handlers (§14) |

Utilities are imported by services and routers but never import services/routers themselves — keeps them at the bottom of the dependency graph alongside models.

---

## 12. Config

- **Single source of truth**: `core/config.py`, a Pydantic `BaseSettings` class — replaces scattered `os.getenv` calls in the current prototype.
- **Environment profiles**: an `ENVIRONMENT` variable (`local`/`staging`/`production`) toggles behavior — `/docs` exposure, debug logging, default-secret fallback allowance (fallback permitted only in `local`; app **fails to start** in `staging`/`production` if a required secret is unset).
- **Key variables**: `DATABASE_URL`, `SECRET_KEY`, `JWT_ALGORITHM`, `ACCESS_TOKEN_EXPIRE_MINUTES`, `REFRESH_TOKEN_EXPIRE_DAYS`, `REDIS_URL`, `CORS_ALLOWED_ORIGINS`, `STORAGE_BACKEND`, `MAX_UPLOAD_SIZE_MB`, `RATE_LIMIT_PER_MINUTE`, `LOG_LEVEL` (full table in `ARCHITECTURE.md` §12).
- **Secrets**: never committed, never hardcoded; injected as environment variables at container start from a managed secrets store in staging/production, `.env` (git-ignored) for local dev only.
- **Dependency injection touchpoint**: `Settings` itself is provided via a cached `Depends(get_settings)` so it's constructed once per process, not re-parsed per request, and can be overridden in tests with a fixture.

---

## 13. Logging

- **Structured JSON logs** everywhere — `core/logging.py` configures the root logger/formatter once at startup.
- **Request correlation**: `middleware/request_id.py` generates/propagates `X-Request-ID`; every log line for that request includes it, and it's echoed back in the response header.
- **Levels**: `DEBUG` (local only), `INFO` (request lifecycle, business events — appointment booked, record created), `WARNING` (auth failures, validation rejections), `ERROR` (unhandled exceptions, stack trace attached).
- **Separate audit stream**: every read/write of `MedicalRecord`, `PatientProfile`, or chatbot PHI context goes through `AuditService` → `AuditLogRepository`, an append-only table distinct from general application logs — required for compliance, queried by admin (`/admin/audit-log`).
- **Aggregation** (production): container stdout shipped to a central store (ELK/Loki+Grafana/managed service), not written to local files on ephemeral containers.

---

## 14. Exception Handling

```mermaid
flowchart TD
    SVC["Service raises domain exception<br/>(no HTTP knowledge)"] --> HIER["AppError base<br/>→ NotFoundError · PermissionDeniedError · ConflictError · ValidationError · ExternalServiceError"]
    HIER --> HANDLER["Centralized handler (core/exceptions.py, registered on app)"]
    HANDLER --> MAP["Maps to HTTP status + consistent envelope:<br/>{ error: { code, message, request_id } }"]

    PYD["Pydantic RequestValidationError"] --> HANDLER
    UNHANDLED["Unhandled exception"] --> CATCHALL["Catch-all handler:<br/>log full stack trace server-side,<br/>return generic 500, no internal detail leaked"]
```

- **Domain exception hierarchy** (`core/exceptions.py`): services raise `NotFoundError`, `PermissionDeniedError`, `ConflictError` (e.g. double-booked slot), `ValidationError`, `ExternalServiceError` — plain Python exceptions with no `status_code` attribute; they don't know they'll become HTTP responses.
- **Centralized FastAPI exception handlers** translate each domain exception type to its HTTP status and the shared error envelope — one parsing path for the frontend regardless of which endpoint failed.
- **Pydantic validation errors** are caught and reshaped into the same envelope rather than FastAPI's default verbose format, so field-level messages render consistently in the UI.
- **Unhandled exceptions** never leak a raw traceback or SQL error to the client — logged in full server-side, `500` returned with only a `request_id` the user can report.

---

## 15. Validation

Two distinct validation tiers, deliberately not merged:

| Tier | Where | Checks |
|---|---|---|
| **Structural** | Pydantic schemas, at the API boundary | Types, required fields, string/enum constraints, format validators (email, date ranges) — e.g. `appointment_date` must be a valid future datetime, `role` must be a valid `Role` enum member |
| **Business-rule** | Service layer | Cross-entity rules that need DB state — e.g. "this doctor has no conflicting appointment at this slot" (`AppointmentService`, via `AppointmentRepository.exists_conflicting_slot`), "this patient is this doctor's patient" before allowing a medical record write |

- **Never trust a client-supplied ID without an ownership check** — a schema can confirm `patient_id` is an integer; only the service layer (with a DB round-trip) can confirm it belongs to the caller.
- **No raw string interpolation into queries anywhere** — validation plus the ORM/query-builder-only rule (§14 of `ARCHITECTURE.md`) structurally rules out injection, independent of input validation quality.
- **Custom Pydantic validators** (`@field_validator`) are used for single-field format rules only; anything requiring a repository call is explicitly kept out of the schema layer and pushed to the service, so schemas remain synchronous, DB-free, and fast to construct/test.
