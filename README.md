# SmartCare — Patient Care Management System

An enterprise-style patient care management system: a FastAPI backend
(JWT auth + refresh tokens, RBAC, object-level authorization) backed by
MySQL, a Streamlit frontend with role-based navigation for **admin**,
**doctor**, and **patient**, and a LangGraph-based AI Assistant that
answers questions about a user's own data through role-scoped tool
calls — never by generating SQL or touching the database directly.

No Docker, Kubernetes, Redis, message queues, or cloud services are
used anywhere in this stack; everything runs as plain local Python
processes against a local (or self-hosted) MySQL instance. See
[`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) for the full rationale.

## Tech stack

| Layer | Technology |
|---|---|
| Backend | FastAPI, SQLAlchemy 2.0, Pydantic v2, Alembic, JWT (python-jose), Passlib/bcrypt |
| Database | MySQL 8 |
| Frontend | Streamlit, Plotly, streamlit-option-menu, streamlit-aggrid, streamlit-calendar |
| AI Assistant | LangChain, LangGraph, Anthropic (Claude) |
| Storage | Local filesystem (no S3/cloud storage) |

## Project structure

```
.
├── backend/
│   ├── app/
│   │   ├── main.py                # FastAPI app factory (create_app)
│   │   ├── ai/                    # LangGraph agent: tools, prompts, graph (Module 18)
│   │   ├── api/v1/
│   │   │   ├── deps.py            # Dependency-injection composition root
│   │   │   ├── router.py          # Aggregates every domain router
│   │   │   └── endpoints/         # One module per domain (auth, doctors, patients,
│   │   │                          #   appointments, medical_records, prescriptions,
│   │   │                          #   health_metrics, reports, analytics, notifications,
│   │   │                          #   chat, files, dashboard, admin)
│   │   ├── core/                  # config, security, exceptions, logging, authorization
│   │   ├── db/                    # session, declarative base, first-run seeding
│   │   ├── middleware/            # request id, structured logging, rate limiting
│   │   ├── models/                # SQLAlchemy 2.0 declarative models
│   │   ├── repositories/          # Data access layer (one per aggregate root)
│   │   ├── schemas/               # Pydantic v2 request/response DTOs
│   │   ├── services/              # Business logic, authorization, transactions
│   │   └── utils/                 # Pagination, local file storage
│   ├── alembic/versions/          # Schema migrations (single consolidated MySQL baseline)
│   ├── requirements/{base,dev,prod}.txt
│   └── tests/{unit,integration}/  # 286 tests
│
├── frontend/
│   ├── app.py                     # Login gate + per-role grouped navigation
│   ├── login.py                   # Login + patient self-registration
│   ├── pages/{admin,doctor,patient,common}.py
│   ├── components/{sidebar,cards}.py
│   ├── utils/api.py                # Authenticated HTTP client (token refresh, error envelope)
│   └── requirements.txt
│
└── docs/                          # Architecture, database, AI assistant, auth, frontend design
```

> **Note:** `backend/main.py`, `models.py`, `schemas.py`, `database.py`, `crud.py`,
> `auth.py`, and `backend/routes/` are leftover files from an early prototype that
> predates the current `backend/app/` package. Nothing in `app/` or the test suite
> imports them — they are dead code and safe to delete. The same applies to the
> root-level `requirements.txt` (superseded by `backend/requirements/*.txt`).

## Setup

### 1. MySQL

Create the database and application user (defaults match `DATABASE_URL` below):

```sql
CREATE DATABASE smartcare_dev CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER 'smartcare'@'localhost' IDENTIFIED BY 'smartcare';
GRANT ALL PRIVILEGES ON smartcare_dev.* TO 'smartcare'@'localhost';
FLUSH PRIVILEGES;
```

### 2. Python environment

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows
pip install -r backend/requirements/dev.txt
pip install -r frontend/requirements.txt
```

### 3. Run migrations

```bash
cd backend
alembic upgrade head
```

This applies the schema and, on first run against an empty `users` table,
seeds a default admin account (`app/db/init_db.py`):

- username: `admin`
- password: `ChangeMe123!` (configurable via `DEFAULT_ADMIN_PASSWORD`)

**Change this password before using the app with real data.**

## Running the app

Two processes, both from the project root (or `backend/`/`frontend/` as noted):

```bash
# Terminal 1 — backend
cd backend
uvicorn app.main:app --host 127.0.0.1 --port 8000

# Terminal 2 — frontend
cd frontend
streamlit run app.py
```

- Frontend: http://localhost:8501
- Backend interactive API docs: http://localhost:8000/docs

The frontend talks to `http://localhost:8000` by default; override with the
`BACKEND_URL` environment variable if the backend runs elsewhere.

## Roles and features

- **Admin** — onboards doctor accounts, manages doctors/patients, manages/reassigns
  appointments, views system-wide analytics and a summary dashboard, sends system
  notifications, browses all users.
- **Doctor** — manages their schedule (today's/upcoming appointments), views their
  own patients (derived from appointment history), writes medical records,
  diagnoses, and prescriptions, records patient vitals/health metrics, writes
  medical reports and surgery history, has their own dashboard summary.
- **Patient** — self-registers, finds/books appointments with doctors, views their
  own medical records, prescriptions, health trends (charted), reports & surgery
  history, has a dashboard summary with upcoming appointment/recent activity.
- **All roles** — in-app notifications, the AI Assistant ("Ask the Assistant"), and
  authenticated file upload/download ("My Files").

## AI Assistant

The assistant (LangGraph + Claude) can only answer using role-scoped read-only
tools that call the same service layer the REST API uses — it never generates
SQL and never touches MySQL directly. See
[`docs/AI_ASSISTANT_ARCHITECTURE.md`](docs/AI_ASSISTANT_ARCHITECTURE.md) and
[`docs/CHATBOT_TOOLS.md`](docs/CHATBOT_TOOLS.md) for the full design, and the
"Known limitations" section below for what's deliberately out of scope in
this pass (write/action tools).

To enable real LLM responses (rather than a graceful "assistant unavailable"
degradation), set `ANTHROPIC_API_KEY` — see Configuration below.

## Configuration

All settings are read via `pydantic-settings` (`backend/app/core/config.py`) with
sane local defaults — no `.env` file is required to run locally. To override,
create `backend/.env`:

```
DATABASE_URL=mysql+pymysql://smartcare:smartcare@localhost:3306/smartcare_dev?charset=utf8mb4
SECRET_KEY=replace-with-a-long-random-value-in-any-shared-environment
DEFAULT_ADMIN_PASSWORD=ChangeMe123!
ANTHROPIC_API_KEY=                # required for real AI Assistant responses
LOG_LEVEL=INFO
```

## Testing

```bash
cd backend
pytest
```

286 tests (unit + integration), no live database required — repositories are
mocked at the unit level; integration tests exercise the real FastAPI app and
dependency-injection graph with only the DB-touching repository calls mocked.

## Documentation

- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) — system-level architecture and module map
- [`docs/BACKEND_ARCHITECTURE.md`](docs/BACKEND_ARCHITECTURE.md) — layered backend design (repository/service/API)
- [`docs/DATABASE_DESIGN.md`](docs/DATABASE_DESIGN.md) — schema, relationships, MySQL-specific notes
- [`docs/AI_ASSISTANT_ARCHITECTURE.md`](docs/AI_ASSISTANT_ARCHITECTURE.md) — LangGraph agent design
- [`docs/CHATBOT_TOOLS.md`](docs/CHATBOT_TOOLS.md) — tool catalog, role scoping, confirmation protocol
- [`docs/AUTHORIZATION_GUIDE.md`](docs/AUTHORIZATION_GUIDE.md) — RBAC + object-level authorization patterns
- [`docs/FRONTEND_DESIGN.md`](docs/FRONTEND_DESIGN.md) — Streamlit page/navigation design
