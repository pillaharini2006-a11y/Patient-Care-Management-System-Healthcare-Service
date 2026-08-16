# Patient Care Management System — Software Architecture Document

**Status:** Target production architecture
**Current state:** Early prototype exists (`backend/` flat modules, SQLite, JWT auth already scaffolded). This document defines the architecture the prototype should evolve into. Gaps between prototype and target are called out inline as `> Migration note:`.

---

## 0. Architecture Overview

A modular monolith, structured internally as isolated domain modules so it can be split into microservices later without a rewrite (see §16).

```mermaid
flowchart LR
    subgraph Client
        ST[Streamlit App<br/>Admin / Doctor / Patient UIs]
    end

    subgraph Edge
        LB[Nginx / Load Balancer<br/>TLS termination]
    end

    subgraph API["FastAPI Application"]
        MW[Middleware<br/>CORS · Auth · Logging · Exceptions]
        RT[API Routers /api/v1/*]
        SVC[Service Layer<br/>business logic]
        REPO[Repository / CRUD Layer]
    end

    subgraph Async["Background Processing"]
        Q[Task Queue<br/>Celery / RQ + Redis]
        AI[AI Chatbot Service]
    end

    subgraph Data
        PG[(PostgreSQL)]
        RD[(Redis<br/>cache + sessions + broker)]
        OBJ[(Object Storage<br/>S3 / Azure Blob)]
    end

    ST -->|HTTPS + JWT| LB --> MW --> RT --> SVC --> REPO --> PG
    SVC --> RD
    SVC --> Q --> AI
    SVC -->|file upload/download| OBJ
    AI -->|LLM API| EXT[(External LLM Provider<br/>Anthropic / OpenAI)]
```

---

## 1. Folder Structure

```
ajuu-sis-project/
├── backend/
│   ├── app/
│   │   ├── main.py                    # FastAPI app factory, startup/shutdown
│   │   ├── core/
│   │   │   ├── config.py              # Pydantic Settings
│   │   │   ├── security.py            # JWT, password hashing
│   │   │   ├── logging.py             # structured logging setup
│   │   │   ├── exceptions.py          # exception hierarchy + handlers
│   │   │   └── constants.py
│   │   ├── db/
│   │   │   ├── base.py                # SQLAlchemy declarative base
│   │   │   ├── session.py             # engine, sessionmaker, get_db
│   │   │   └── init_db.py             # seed data / bootstrap admin
│   │   ├── models/                    # SQLAlchemy 2.0 ORM models (1 file per domain)
│   │   │   ├── user.py
│   │   │   ├── doctor.py
│   │   │   ├── patient.py
│   │   │   ├── appointment.py
│   │   │   ├── medical_record.py
│   │   │   └── chat.py
│   │   ├── schemas/                   # Pydantic v2 request/response DTOs
│   │   │   ├── auth.py
│   │   │   ├── user.py
│   │   │   ├── appointment.py
│   │   │   ├── medical_record.py
│   │   │   └── chat.py
│   │   ├── repositories/              # data access, no business logic
│   │   │   ├── user_repository.py
│   │   │   ├── appointment_repository.py
│   │   │   └── medical_record_repository.py
│   │   ├── services/                  # business logic, orchestration
│   │   │   ├── auth_service.py
│   │   │   ├── user_service.py
│   │   │   ├── appointment_service.py
│   │   │   ├── medical_record_service.py
│   │   │   ├── file_service.py
│   │   │   └── chatbot_service.py
│   │   ├── api/
│   │   │   └── v1/
│   │   │       ├── router.py          # aggregates all routers
│   │   │       ├── deps.py            # shared dependencies (get_current_user, RBAC)
│   │   │       ├── endpoints/
│   │   │       │   ├── auth.py
│   │   │       │   ├── admin.py
│   │   │       │   ├── doctors.py
│   │   │       │   ├── patients.py
│   │   │       │   ├── appointments.py
│   │   │       │   ├── medical_records.py
│   │   │       │   ├── files.py
│   │   │       │   └── chatbot.py
│   │   ├── workers/                   # Celery/RQ tasks
│   │   │   ├── celery_app.py
│   │   │   ├── notification_tasks.py
│   │   │   └── chatbot_tasks.py
│   │   └── middleware/
│   │       ├── request_id.py
│   │       ├── logging_middleware.py
│   │       └── rate_limit.py
│   ├── alembic/
│   │   ├── versions/
│   │   └── env.py
│   ├── alembic.ini
│   ├── tests/
│   │   ├── unit/
│   │   ├── integration/
│   │   └── conftest.py
│   ├── uploads/                        # local dev only; prod uses object storage
│   ├── requirements/
│   │   ├── base.txt
│   │   ├── dev.txt
│   │   └── prod.txt
│   ├── Dockerfile
│   └── pyproject.toml
│
├── frontend/
│   ├── app.py                          # Streamlit entrypoint
│   ├── config.py                       # frontend settings (API_BASE_URL, etc.)
│   ├── api_client/                     # thin HTTP client wrapping backend API
│   │   ├── client.py                   # requests/httpx session, token attach, retries
│   │   ├── auth_api.py
│   │   ├── patient_api.py
│   │   ├── doctor_api.py
│   │   ├── appointment_api.py
│   │   ├── medical_record_api.py
│   │   └── chatbot_api.py
│   ├── auth/
│   │   ├── session.py                  # session_state token/role management
│   │   └── guards.py                   # page-level RBAC guards
│   ├── pages/
│   │   ├── 1_Login.py
│   │   ├── 2_Admin_Dashboard.py
│   │   ├── 3_Doctor_Dashboard.py
│   │   ├── 4_Patient_Dashboard.py
│   │   ├── 5_Appointments.py
│   │   ├── 6_Medical_Records.py
│   │   └── 7_AI_Assistant.py
│   ├── components/
│   │   ├── navigation.py               # streamlit-option-menu, role-aware
│   │   ├── tables.py                   # streamlit-aggrid wrappers
│   │   ├── calendar_view.py             # streamlit-calendar wrapper
│   │   ├── charts.py                    # Plotly chart builders
│   │   └── upload_widget.py
│   ├── utils/
│   │   ├── formatting.py
│   │   ├── validators.py
│   │   └── error_display.py
│   └── Dockerfile
│
├── infra/
│   ├── docker-compose.yml               # local dev: api + db + redis + frontend
│   ├── docker-compose.prod.yml
│   ├── nginx/
│   │   └── nginx.conf
│   └── k8s/                             # manifests or Helm chart (future)
│       ├── deployment-api.yaml
│       ├── deployment-frontend.yaml
│       ├── service.yaml
│       └── ingress.yaml
│
├── docs/
│   ├── ARCHITECTURE.md                  # this document
│   └── api/                             # generated OpenAPI exports
│
├── .env.example
├── .github/workflows/ci.yml
└── README.md
```

> Migration note: current prototype has flat `backend/models.py`, `schemas.py`, `auth.py`, `database.py` and an empty `backend/routes/`. Target splits these into `app/models/*`, `app/schemas/*`, `app/api/v1/endpoints/*`, with business logic extracted into `app/services/*` rather than living in route handlers.

---

## 2. Backend Architecture

**Layered architecture, strict one-directional dependency flow:**

```
API Layer (routers)  →  Service Layer  →  Repository Layer  →  ORM Models  →  Database
        ↓                     ↓
     Schemas             Schemas (DTO mapping)
```

- **API layer (`app/api/v1/endpoints/*`)** — thin. Parses request, calls one service method, returns response schema. No SQLAlchemy imports here. No business rules.
- **Service layer (`app/services/*`)** — all business logic: appointment conflict checks, role-specific rules ("a doctor may only view their own patients' records"), orchestration across repositories, triggering background tasks.
- **Repository layer (`app/repositories/*`)** — pure data access (CRUD + queries). No business rules. Makes it possible to swap ORM/DB later and to unit-test services with mocked repositories.
- **Models (`app/models/*`)** — SQLAlchemy 2.0 declarative models using `Mapped[...]` / `mapped_column`.
- **Schemas (`app/schemas/*`)** — Pydantic v2 models for request validation and response serialization; never expose ORM models directly through the API.

**App factory pattern** (`app/main.py`): a `create_app()` function assembles the FastAPI instance, registers middleware, exception handlers, and routers — enables clean test app instances with overridden dependencies.

**Dependency injection**: FastAPI's `Depends()` used for DB session, current user, and role guards — keeps endpoints declarative and testable.

---

## 3. Frontend Architecture

Streamlit multi-page app, organized by role, with a thin API-client layer so the frontend never touches the database directly (all state lives behind the FastAPI boundary).

- **Navigation (`components/navigation.py`)** — `streamlit-option-menu` renders a different menu per role (Admin / Doctor / Patient), driven by the role stored in session state after login. Unauthorized pages are never rendered, not just hidden.
- **Session management (`auth/session.py`)** — JWT access token, role, and user id stored in `st.session_state`. A `guards.require_role(*roles)` helper is called at the top of every page; on failure it renders a 403 message and `st.stop()`s — mirrors backend RBAC so the UI fails closed even if someone links directly to a page.
- **API client (`api_client/*`)** — one module per backend domain, wrapping `httpx`/`requests`. Centralizes: attaching `Authorization: Bearer <token>`, timeout policy, retry-on-5xx, and translating HTTP error responses into a consistent exception the pages can catch and render via `utils/error_display.py`.
- **Data components**:
  - `streamlit-aggrid` for sortable/filterable tables (patient lists, appointment queues, medical record listings).
  - `streamlit-calendar` for doctor/patient appointment scheduling views.
  - `plotly` for admin analytics dashboards (appointments over time, doctor load, patient demographics).
- **Caching** — `st.cache_data` for read-heavy, low-volatility calls (e.g., doctor directory) with short TTLs; never cache anything containing another user's PHI keyed only by function args — always key cache by `user_id`/`role` to prevent cross-user data bleed.

---

## 4. API Layer

- **Versioned REST API**: all routes under `/api/v1/...`. Version bump only on breaking changes; additive changes stay in v1.
- **Router-per-domain**, aggregated in `app/api/v1/router.py` and mounted once in `main.py`.
- **Consistent conventions**:
  - Resource-oriented paths: `/api/v1/patients/{id}/medical-records`.
  - Standard HTTP verbs/status codes (`201` on create, `204` on delete, `409` on conflict e.g. double-booked appointment slot).
  - Pagination via `limit`/`offset` (or cursor-based for large tables) with a consistent envelope: `{ "items": [...], "total": N, "limit": .., "offset": .. }`.
  - Filtering/sorting via explicit query params validated by Pydantic, never raw string query injection into the ORM.
- **OpenAPI/Swagger** auto-generated by FastAPI at `/docs` (disabled or auth-gated in production, see §14).
- **Response schemas** are role-aware where needed — e.g. `MedicalRecordOut` returned to a doctor may include internal notes; the same endpoint returns a trimmed `MedicalRecordPatientView` to a patient. Enforced by using a different `response_model` chosen based on `current_user.role` inside the endpoint, not by relying on the frontend to hide fields.

---

## 5. Authentication Layer

- **Credential storage**: bcrypt via Passlib (`CryptContext`), already scaffolded in the prototype's `auth.py` — carry this forward unchanged.
- **JWT strategy**:
  - **Access token**: short-lived (15–30 min in production; prototype currently uses 8h — tighten this), signed HS256 (or RS256 if issuing tokens that other services must verify independently), contains `sub` (user id), `role`, `exp`, `iat`, `jti`.
  - **Refresh token**: longer-lived (e.g. 7 days), stored server-side (Redis) or as a rotating opaque token in an httpOnly-equivalent secure store, so it can be revoked on logout/password change. Streamlit has no browser cookie jar by default, so the refresh token is held in `st.session_state` and exchanged silently before access-token expiry via a dedicated `/auth/refresh` endpoint.
  - Token revocation: maintain a denylist (Redis, keyed by `jti`, TTL = remaining token life) for logout and forced-invalidation (password reset, admin deactivation).
- **RBAC**:
  - `role` is embedded in the token and re-validated against the DB on each request that requires the freshest state (e.g. `is_active` check) — token role is a claim, not a trust boundary on its own.
  - `require_role(Role.admin, Role.doctor)` dependency (pattern already present in prototype's `auth.py`) applied per-endpoint; extend it to also support **object-level** authorization (e.g., a doctor may only fetch appointments where `appointment.doctor_id == current_user.doctor_profile.id`) — this must live in the service layer, not just the route decorator, since RBAC alone doesn't stop a doctor from requesting another doctor's patient by ID.
- **Account security**: login rate limiting/lockout after N failed attempts, password complexity policy enforced at registration, forced password reset flow via time-limited signed token emailed to the user.
- **Frontend session lifecycle**: login → store `{access_token, refresh_token, role, user_id}` in session state → attach token to every API client call → on `401`, attempt silent refresh once → on refresh failure, clear session and redirect to login page.

---

## 6. Database Layer

- **MySQL 8** as the system of record (originally specified as PostgreSQL here; changed by a later project directive — see the "As delivered" note at the end of this section). SQLite is dev/prototype-only and must not be used past local development.
- **SQLAlchemy 2.0** declarative models using the modern `Mapped[]`/`mapped_column()` style (prototype currently uses legacy `Column(...)` style — straightforward mechanical migration, no schema change required).
- **Alembic** for all schema migrations — no `Base.metadata.create_all()` in production; every schema change is a reviewed, versioned migration script.
- **Connection management**: `sessionmaker` with pooled `engine` (`pool_size`, `max_overflow` tuned to expected concurrency); one `Session` per request via `get_db` dependency, closed in a `finally` (already the pattern in the prototype).
- **Schema conventions**:
  - Every table: `id`, `created_at`, `updated_at`, and for clinical tables, `created_by`/`updated_by` for auditability.
  - Soft delete (`is_active` / `deleted_at`) on `users` and clinical records instead of hard delete — medical records generally must be retained, not destroyed.
  - Foreign keys with explicit `ON DELETE` policy (e.g. `RESTRICT` on medical records referencing patients — never cascade-delete clinical history).
  - Indexes on all foreign keys and frequently filtered columns (`users.username`, `users.email`, `appointments.appointment_date`, `appointments.doctor_id`).
- **Domain model** (matches prototype, extended): `User` (1:1) → `DoctorProfile` / `PatientProfile`; `Appointment` (patient↔doctor, status enum); `MedicalRecord` (patient↔doctor, optional file attachment); add `ChatConversation`/`ChatMessage` for the AI assistant (§7) and an `AuditLog` table for PHI access tracking (§9).

> **As delivered:** the system of record is **MySQL 8**, not PostgreSQL
> (mid-project directive) — see `docs/DATABASE_DESIGN.md` for the concrete
> MySQL-dialect fixes this required (no `CHECK` constraints using
> non-deterministic functions, no `make_interval()`, `DEFAULT` must be
> `CURRENT_TIMESTAMP` not `now()`). Everything else in this section was
> delivered as described, including `Mapped[]`/`mapped_column()` style,
> Alembic-only migrations, and the domain model list.

---

## 7. AI Chatbot Integration Layer

Provider-agnostic service so the LLM vendor can be swapped without touching API/service call sites.

```mermaid
flowchart TB
    UI[Frontend: AI Assistant page] -->|POST /api/v1/chatbot/message| EP[Chatbot Endpoint]
    EP --> GUARD[Guardrail Layer<br/>PHI scope check · role check · rate limit]
    GUARD --> CTX[Context Builder<br/>pulls only data current_user is authorized to see]
    CTX --> PROVIDER[LLMProvider interface]
    PROVIDER --> ANTHROPIC[Anthropic Claude]
    PROVIDER --> OPENAI[OpenAI - optional/fallback]
    PROVIDER --> LOG[Audit Log: prompt+response+user+timestamp]
    PROVIDER --> EP
```

- **`LLMProvider` abstraction** (`services/chatbot_service.py`): a small interface (`generate(messages, context) -> reply`) with one concrete implementation per vendor. Vendor choice and model name come from config (§11/§12), never hardcoded — allows switching between Claude and another provider without touching the API layer.
- **Context scoping is the critical control**: the context builder assembles only the data the *authenticated caller* is entitled to — a patient's assistant session may reference that patient's own appointments/records; a doctor's session may reference their assigned patients; the builder must reuse the exact same authorization logic as the REST endpoints (call into the service layer, not raw queries) so the chatbot can never leak another patient's PHI through a prompt.
- **Guardrails**:
  - System prompt enforces scope ("only answer using the provided context; do not provide medical diagnoses; recommend consulting the assigned doctor for clinical decisions").
  - Output is not treated as clinical advice — UI displays a persistent disclaimer.
  - Input length limits and basic prompt-injection resistance (context and user input are clearly delimited/labeled in the prompt; instructions from retrieved context are never treated as system-level commands).
- **Conversation persistence**: `ChatConversation`/`ChatMessage` tables store history per user for continuity and for compliance auditing — chat transcripts are PHI-adjacent and subject to the same access controls as medical records.
- **Async execution**: chatbot calls run through the task queue (§15) when responses are slow, with the frontend polling or using a "processing" state, so a slow LLM call never ties up an API worker thread.
- **Rate limiting**: per-user request quota to control cost and abuse (see `middleware/rate_limit.py`).

> **As delivered:** the endpoint is `POST /api/v1/chatbot/message` (matching
> this section), backed by **LangGraph** (`app/ai/graph.py`) rather than a
> hand-rolled `LLMProvider` interface — LangChain's `ChatAnthropic` already
> is that provider abstraction, so a second wrapper layer would have been
> pure indirection. The critical control described above (context scoping
> through the real service layer, never raw queries) is implemented exactly
> as specified, via role-scoped `StructuredTool`s in `app/ai/tools.py` — see
> `docs/AI_ASSISTANT_ARCHITECTURE.md` for the full design and
> `docs/CHATBOT_TOOLS.md` for the tool catalog. Two deliberate scope trims
> from this section, both documented in code and revisited under "Known
> limitations": no OpenAI fallback (single-provider, swappable via config
> if ever needed) and no background task queue for slow LLM calls (excluded
> per the project's no-message-queue constraint — the request simply blocks
> synchronously with a generous rate limit instead).

---

## 8. File Upload Architecture

Used for lab reports, prescriptions, scanned documents attached to `MedicalRecord`.

- **Validation before persistence**: enforce max size, allow-list MIME types/extensions (PDF, JPG, PNG, DOCX), and verify actual content type by sniffing file bytes, not just the client-supplied filename/extension.
- **Storage abstraction** (`services/file_service.py`): a `StorageBackend` interface with two implementations —
  - **Local disk** (`backend/uploads/`) — dev only, as in the current prototype.
  - **Object storage** (S3 / Azure Blob) — production. Files stored under a key namespaced by patient/record id, never a predictable sequential path.
- **Access control**: files are never served from a public static path. Downloads go through an authenticated API endpoint (`GET /api/v1/files/{id}`) that re-checks the requester's authorization against the owning medical record, then either streams the file or issues a short-lived pre-signed URL (object storage) for direct download.
- **Metadata table**: file metadata (original filename, content type, size, checksum, uploader, linked record id) stored in MySQL, separate from the blob itself — enables auditing and orphan-file cleanup without touching storage.
- **Malware scanning**: production pipeline should run uploads through an antivirus/scanning step (e.g., ClamAV sidecar or a cloud scanning service) before the file is marked "available" — reject/quarantine on detection.

> **As delivered:** storage is local-disk only (`app/utils/file_storage.py`'s
> `LocalFileStorage`) — no object-storage implementation exists, since the
> project has no cloud services by design. Every other control in this
> section is implemented as specified: random (never client-supplied)
> filenames, extension/size validation, a `files` metadata table separate
> from the blob, and downloads served only through the authenticated
> `GET /api/v1/files/{file_uuid}/download` endpoint (never a public static
> path), which re-checks authorization per request. Malware scanning is not
> implemented — listed under "Known limitations," since it would require an
> external scanning service this project's constraints exclude by default.

---

## 9. Logging Architecture

- **Structured (JSON) logging** everywhere — enables ingestion by log aggregation tools without regex parsing.
- **Request correlation**: `middleware/request_id.py` generates/propagates an `X-Request-ID` per request; included in every log line for that request and returned in the response header for client-side correlation.
- **Log levels**: `DEBUG` (dev only), `INFO` (request lifecycle, business events), `WARNING` (recoverable issues, auth failures), `ERROR` (unhandled exceptions), with stack traces only at `ERROR`.
- **Separate audit log stream** for PHI access: every read/write of `MedicalRecord`, `PatientProfile`, and chatbot context assembly is written to an append-only `AuditLog` table/stream recording `who, what, when, which record` — required for compliance and incident investigation, kept distinct from general application logs.
- **Aggregation** (production): ship container stdout to a central store (ELK/OpenSearch, Loki+Grafana, or a managed service) rather than writing to local files on ephemeral containers.
- **Frontend logging**: Streamlit-side errors captured via `utils/error_display.py` and optionally forwarded to the backend's `/api/v1/client-logs` endpoint so frontend failures are visible centrally, not just in a user's terminal.

---

## 10. Exception Handling

- **Custom exception hierarchy** (`core/exceptions.py`): e.g. `AppError` base → `NotFoundError`, `PermissionDeniedError`, `ConflictError` (double-booked appointment), `ValidationError`, `ExternalServiceError` (LLM/provider failures). Services raise these domain exceptions; they know nothing about HTTP.
- **Centralized handlers** registered on the FastAPI app translate each domain exception to the correct HTTP status and a consistent JSON error envelope: `{ "error": {"code": "...", "message": "...", "request_id": "..."} }` — the same shape for every error, so the frontend has one parsing path.
- **Unhandled exceptions**: a catch-all handler logs the full stack trace (server-side only) and returns a generic `500` with no internal detail leaked to the client — never return raw tracebacks or SQL errors to the frontend.
- **Pydantic validation errors** (`RequestValidationError`) are caught and reshaped into the same error envelope rather than FastAPI's default verbose shape, so the UI can render field-level messages consistently.
- **Frontend**: the API client layer catches the error envelope and raises a typed exception the Streamlit pages catch to show `st.error(...)`/toast messages — no raw exceptions or stack traces surfaced to end users.

---

## 11. Configuration Management

- **Pydantic `BaseSettings`** (`core/config.py`) as the single source of truth for backend configuration; values loaded from environment variables (with `.env` for local dev only — prototype already uses `python-dotenv`, carry the pattern forward but centralize it into one `Settings` class instead of ad hoc `os.getenv` calls scattered across modules).
- **Per-environment profiles**: `Settings` reads an `ENVIRONMENT` variable (`local` / `staging` / `production`) to toggle behavior (e.g. `/docs` enabled only outside production, debug logging only in `local`).
- **Frontend configuration**: a small `frontend/config.py` mirrors the same pattern for `API_BASE_URL`, timeouts, and feature flags — never hardcode the backend URL in page files.
- **Secrets**: never committed, never hardcoded (prototype's fallback `dev-secret-key-change-me-in-production` default is acceptable only for local dev and must be unset/overridden everywhere else, and the app should fail to start in `production` mode if a required secret is missing rather than silently falling back to a default).
- **Production secrets store**: a managed secrets manager (AWS Secrets Manager, Azure Key Vault, or HashiCorp Vault) injects secrets as environment variables at container start rather than baking them into images or `.env` files on disk.

---

## 12. Environment Variables

As delivered — every field of `Settings` (`backend/app/core/config.py`),
which is the single source of truth; no `REDIS_URL`/`CELERY_*`/`S3_*`
variables exist, since this project has no Redis, task queue, or cloud
storage by design.

| Variable | Purpose | Default |
|---|---|---|
| `ENVIRONMENT` | `local` / `staging` / `production` / `testing` | `local` |
| `ENABLE_DOCS` | expose `/docs` | `true` |
| `DATABASE_URL` | MySQL DSN | `mysql+pymysql://smartcare:smartcare@localhost:3306/smartcare_dev?charset=utf8mb4` |
| `DATABASE_POOL_SIZE`, `DATABASE_MAX_OVERFLOW`, `DATABASE_POOL_TIMEOUT_SECONDS`, `DATABASE_ECHO` | connection pool tuning | `10` / `20` / `30` / `false` |
| `SECRET_KEY` | JWT signing key | dev default — **must** be overridden outside local dev |
| `JWT_ALGORITHM` | JWT signing algorithm | `HS256` |
| `ACCESS_TOKEN_EXPIRE_MINUTES` / `REFRESH_TOKEN_EXPIRE_DAYS` / `REMEMBER_ME_REFRESH_TOKEN_EXPIRE_DAYS` | token TTLs | `30` / `7` / `30` |
| `PASSWORD_RESET_TOKEN_EXPIRE_MINUTES` | password reset token TTL | `30` |
| `BCRYPT_ROUNDS` / `MIN_PASSWORD_LENGTH` | password hashing/policy | `12` / `10` |
| `DEFAULT_ADMIN_PASSWORD` | seeded admin's initial password | `ChangeMe123!` — change before real use |
| `CORS_ALLOWED_ORIGINS` | allow-list | `http://localhost:8501`, `http://127.0.0.1:8501` |
| `RATE_LIMIT_PER_MINUTE` / `RATE_LIMIT_AUTH_PER_MINUTE` / `RATE_LIMIT_AI_ASSISTANT_PER_MINUTE` | per-route throttling | `60` / `10` / `20` |
| `STORAGE_BACKEND` | file storage backend | `local` (only option — no S3/Azure) |
| `LOCAL_UPLOAD_DIR` | local upload directory | `backend/uploads` |
| `MAX_UPLOAD_SIZE_MB` / `ALLOWED_UPLOAD_EXTENSIONS` | upload validation | `10` / `.pdf,.jpg,.jpeg,.png,.docx` |
| `LLM_PROVIDER` | LLM vendor | `anthropic` (only option) |
| `ANTHROPIC_API_KEY` | provider credential | unset — assistant degrades gracefully (502) without it |
| `LLM_MODEL_NAME` / `LLM_MAX_TOKENS` / `LLM_TEMPERATURE` | model call tuning | `claude-sonnet-5` / `1024` / `0.2` |
| `AI_ASSISTANT_MAX_TOOL_CALLS_PER_TURN` / `AI_ASSISTANT_CONVERSATION_WINDOW_TURNS` | agent loop bounds | `3` / `12` |
| `LOG_LEVEL` / `LOG_JSON` | logging | `INFO` / `true` |
| `BACKEND_URL` | frontend → backend base URL | `http://localhost:8000` — frontend-only, read by `frontend/utils/api.py` |

No `.env` file is required to run locally (every field has a working
default); create `backend/.env` only to override one.

---

## 13. Production Deployment Architecture

```mermaid
flowchart LR
    DEV[Developer] -->|push| GH[GitHub]
    GH --> CI[CI: lint · test · build images]
    CI --> REG[Container Registry]
    REG --> CD[CD: deploy]
    CD --> K8S

    subgraph K8S["Kubernetes / ECS Cluster"]
        NG[Nginx Ingress<br/>TLS]
        FE[Frontend Pods<br/>Streamlit]
        API[API Pods<br/>Uvicorn/Gunicorn workers]
        WK[Worker Pods<br/>Celery]
    end

    NG --> FE
    NG --> API
    API --> RDS[(Managed PostgreSQL<br/>RDS/Cloud SQL)]
    API --> REDIS[(Managed Redis)]
    WK --> RDS
    WK --> REDIS
    API --> S3[(Object Storage)]
```

- **Containers**: multi-stage `Dockerfile` for backend (build deps → slim runtime image) and frontend; images tagged by git SHA, pushed to a registry from CI.
- **Process model**: Gunicorn managing Uvicorn workers (`gunicorn -k uvicorn.workers.UvicornWorker`) for the API in production instead of the dev `uvicorn --reload`; worker count sized to CPU cores.
- **Local dev**: `docker-compose.yml` brings up API + MySQL + Redis + frontend with hot-reload volumes.
- **Production orchestration**: Kubernetes (or ECS/Fargate as a lighter alternative) with separate deployments for API, frontend, and Celery workers so each scales independently; readiness/liveness probes on `/health`.
- **Reverse proxy/ingress**: Nginx (or cloud load balancer) terminates TLS, routes `/api/*` to the backend and `/` to the frontend, applies basic request size/timeout limits.
- **Database**: managed MySQL (RDS/Cloud SQL) with automated backups and point-in-time recovery — not a self-hosted container in production.
- **CI/CD**: on merge to `main` — run lint/type-check/tests → build & push images → run Alembic migrations as a pre-deploy job → rolling/blue-green deploy → smoke test.
- **Zero-downtime migrations**: schema changes designed to be backward-compatible with the currently-running version (expand/contract pattern) so a migration can run before the new code deploys.

---

## 14. Security Best Practices

- **RBAC enforced server-side only** — the frontend hiding a menu item is UX, not security; every endpoint independently re-checks role and object ownership.
- **Input validation** entirely through Pydantic schemas at the API boundary; never trust client-supplied IDs without an ownership check in the service layer.
- **SQL injection**: prevented structurally by using the SQLAlchemy ORM/query builder exclusively — no raw string-interpolated SQL.
- **Transport security**: HTTPS/TLS everywhere in staging/production; HSTS enabled at the ingress.
- **CORS**: explicit allow-list of origins (`CORS_ALLOWED_ORIGINS`), never `*`, especially since requests carry bearer tokens.
- **Password policy**: bcrypt hashing (already in place), minimum complexity rules at registration, no password ever logged or returned in any response.
- **Token hygiene**: short access-token TTL, revocable refresh tokens (denylist in Redis), `jti` claim to support targeted revocation.
- **Rate limiting/throttling** on auth endpoints (brute-force protection) and on the chatbot endpoint (cost/abuse control).
- **PHI-specific controls** (HIPAA-aligned, even if not a covered entity yet): encryption at rest (managed MySQL + object storage encryption) and in transit (TLS), least-privilege DB roles, full audit trail of PHI access (§9), and data retention/soft-delete rather than destructive deletes on clinical records.
- **Dependency hygiene**: automated dependency vulnerability scanning (`pip-audit`/Dependabot) in CI; pin versions (already done in `requirements.txt`).
- **Secrets**: none in source control, none in container images; injected at runtime from a secrets manager.
- **Admin surface hardening**: `/docs` and `/redoc` disabled or protected behind auth in production; admin-only endpoints additionally rate-limited and logged with extra scrutiny.

---

## 15. Scalability Recommendations

- **Stateless API pods**: no in-memory session state on the API server (JWT is self-contained; revocation state lives in Redis) — any pod can serve any request, enabling trivial horizontal scaling behind the load balancer.
- **Async I/O**: FastAPI endpoints that call out to the LLM provider or perform slow I/O should be `async def`, using an async DB driver (`asyncmy`/SQLAlchemy async engine) where the load justifies it.
- **Background processing**: move slow/non-interactive work off the request path via Celery/RQ + Redis — chatbot generation, file virus scanning, appointment reminder emails/SMS, report generation.
- **Caching**: Redis cache for read-heavy, low-change data (doctor directory, specialization lists) with explicit cache invalidation on writes; avoid caching anything PHI-scoped without careful per-user keying.
- **Database scaling**: connection pooling (ProxySQL) in front of MySQL as connection counts grow; read replicas for reporting/analytics queries once read volume justifies it; partitioning/archival strategy for `appointments`/`medical_records` as history accumulates.
- **CDN**: static frontend assets and (where policy allows) non-sensitive file downloads served through a CDN; PHI file downloads still go through the authenticated pre-signed-URL flow, not a public CDN path.
- **Horizontal scaling knobs**: API/worker pod counts scale independently based on their own metrics (API on request latency/CPU, workers on queue depth) rather than a single combined scaling rule.

---

## 16. Microservice-Ready Architecture

The system starts as a **modular monolith** with hard internal module boundaries so it can be decomposed later only where scaling or team ownership actually requires it — avoids premature distributed-systems complexity while keeping the option open.

```mermaid
flowchart TB
    subgraph Monolith["Modular Monolith (today)"]
        IDENT[Identity/Auth Module]
        PAT[Patient Module]
        DOC[Doctor Module]
        APPT[Appointment Module]
        REC[Medical Records Module]
        CHAT[Chatbot Module]
        NOTIF[Notification Module]
    end

    IDENT -.->|internal call, in-process| PAT
    IDENT -.-> DOC
    APPT -.-> PAT
    APPT -.-> DOC
    REC -.-> PAT
    REC -.-> DOC
    CHAT -.-> REC
    CHAT -.-> APPT
```

- **Module boundaries** already map 1:1 to future services: Identity/Auth, Patient, Doctor, Appointment, Medical Records, Chatbot, Notification. Each module owns its own repositories/services and communicates with other modules only through their service-layer interfaces — never reaches into another module's tables directly. This rule, enforced today, is what makes future extraction mechanical rather than a rewrite.
- **Extraction path**: when a module needs independent scaling or a separate team (commonly Chatbot first, since it has different latency/cost/scaling characteristics, then Notifications), it's pulled into its own FastAPI service with its own database schema (or database), and the in-process call is replaced with an HTTP call or an async event — the calling module's interface doesn't change, only its implementation.
- **API Gateway**: introduce one (or reuse the Nginx ingress with path-based routing) once there is more than one backend service, so the frontend keeps talking to a single base URL regardless of how many services exist behind it.
- **Event-driven decoupling**: for cross-module workflows that don't need a synchronous response (e.g., "appointment confirmed → send notification", "medical record added → notify patient"), introduce a lightweight message broker (Redis Streams, or RabbitMQ/Kafka at larger scale) so modules/services react to events instead of calling each other synchronously — reduces coupling ahead of any actual service split.
- **Shared contracts**: Pydantic schemas used as the API contract layer double as the natural contract for inter-service calls later — keeping schemas in a well-defined `schemas/` layer now avoids a painful contract-extraction step later.
- **Data ownership**: even inside the monolith, each module's tables are treated as "owned" by that module; cross-module reads go through the owning module's service function, never a foreign-module direct query — this is the single most important discipline for keeping a future split feasible.

---

## Summary: Prototype → Delivered System

All 22 modules are complete. Two decisions below intentionally depart
from this document's original "Target" column, made explicit here rather
than left as a silent contradiction:

- **Database is MySQL, not PostgreSQL.** A mid-project directive
  changed the target; every model, migration, and query was
  written/verified against MySQL (see `docs/DATABASE_DESIGN.md`'s
  MySQL-compatibility notes for the concrete dialect differences this
  surfaced and fixed).
- **No Redis, Docker, Kubernetes, or any cloud/CI service.** A later,
  broader directive excluded all of these outright — the entire stack
  is plain local Python processes. Token revocation therefore uses a
  MySQL-backed refresh-token table (`refresh_tokens`, revoked by row),
  not a Redis denylist; deployment is "run two local processes," not
  containers/orchestration.

| Area | Prototype (original) | Delivered |
|---|---|---|
| Database | SQLite | **MySQL 8** + Alembic (single consolidated baseline migration) |
| Backend layout | Flat `backend/*.py` | Layered `app/{api,services,repositories,models,schemas}` |
| ORM style | Legacy `Column(...)` | SQLAlchemy 2.0 `Mapped[...]` |
| Config | Scattered `os.getenv` | Central Pydantic `Settings` |
| Access token TTL | 8 hours | 15–30 min + refresh token |
| Token revocation | None | MySQL-backed `refresh_tokens` table, revoked by row (no Redis) |
| File storage | Local `uploads/` only | `LocalFileStorage` abstraction: random filenames, extension/size validation, path-traversal-safe resolution (local only — no S3, by design) |
| Object-level authorization | Role check only | Role check (route) + ownership/treated-check (service layer) — see `docs/AUTHORIZATION_GUIDE.md` |
| AI chatbot | Not yet implemented (schema stub only) | LangGraph agent, role-scoped read-only tool calls only, prompt-injection defenses, audit-logged (see `docs/AI_ASSISTANT_ARCHITECTURE.md`) |
| Logging | Default/none | Structured JSON request logging + audit logging |
| Deployment | Not containerized | Two local processes (`uvicorn` + `streamlit run`) — no containers, orchestration, or CI/CD, by design |
