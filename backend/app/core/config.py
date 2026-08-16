"""Centralized application configuration (ARCHITECTURE.md §11/§12).

`Settings` is the single source of truth for every environment-derived
value in the backend — no other module reads `os.environ` directly. Use
`get_settings()` (process-wide cached) as a FastAPI dependency, or import
the module-level `settings` singleton for non-request contexts (Alembic's
`env.py`, scripts, the AI assistant runtime).
"""

from __future__ import annotations

from enum import Enum
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[3]


class Environment(str, Enum):
    """Deployment environment; drives which config toggles apply (ARCHITECTURE.md §11)."""

    LOCAL = "local"
    TESTING = "testing"
    STAGING = "staging"
    PRODUCTION = "production"


class Settings(BaseSettings):
    """Validated application settings loaded from environment variables / `.env`."""

    model_config = SettingsConfigDict(
        env_file=str(REPO_ROOT / ".env"),
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    # --- Application ---
    PROJECT_NAME: str = "SmartCare Patient Care Management System"
    APP_VERSION: str = "0.1.0"
    API_V1_PREFIX: str = "/api/v1"
    ENVIRONMENT: Environment = Environment.LOCAL
    ENABLE_DOCS: bool = True

    # --- Database (DATABASE_DESIGN.md) ---
    # mysql+pymysql: PyMySQL is a pure-Python driver — no MySQL client
    # library/headers needed to `pip install` it, which matters for this
    # project's "runs locally, no Docker" constraint (unlike `mysqlclient`,
    # which needs a compiled MySQL client lib present on the machine).
    DATABASE_URL: str = "mysql+pymysql://smartcare:smartcare@localhost:3306/smartcare_dev?charset=utf8mb4"
    DATABASE_POOL_SIZE: int = 10
    DATABASE_MAX_OVERFLOW: int = 20
    DATABASE_POOL_TIMEOUT_SECONDS: int = 30
    DATABASE_ECHO: bool = False

    # --- Security / JWT (ARCHITECTURE.md §5) ---
    SECRET_KEY: str = "dev-secret-key-change-me-in-production"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    REMEMBER_ME_REFRESH_TOKEN_EXPIRE_DAYS: int = 30
    PASSWORD_RESET_TOKEN_EXPIRE_MINUTES: int = 30
    BCRYPT_ROUNDS: int = 12
    MIN_PASSWORD_LENGTH: int = 10
    # Used only to bootstrap the first admin account when ENVIRONMENT=local
    # (app.db.init_db.seed_default_admin, called from the app lifespan) —
    # never auto-seeded in staging/production; see that function's docstring.
    DEFAULT_ADMIN_PASSWORD: str = "ChangeMe123!"

    # --- CORS ---
    CORS_ALLOWED_ORIGINS: list[str] = ["http://localhost:8501", "http://127.0.0.1:8501"]

    # --- Rate limiting ---
    # In-memory (slowapi/limits), not Redis: the stated tech stack has no
    # Redis and the deployment target is a single EC2 instance, not a
    # cluster — see BACKEND_ARCHITECTURE.md's config section for the
    # documented deviation from ARCHITECTURE.md's Redis-based design.
    RATE_LIMIT_PER_MINUTE: int = 60
    RATE_LIMIT_AUTH_PER_MINUTE: int = 10
    RATE_LIMIT_AI_ASSISTANT_PER_MINUTE: int = 20

    # --- File storage ---
    # Local filesystem only — no AWS/S3 in this build (project constraint:
    # runs locally with only Python + MySQL, no cloud services).
    STORAGE_BACKEND: Literal["local"] = "local"
    LOCAL_UPLOAD_DIR: str = str(REPO_ROOT / "backend" / "uploads")
    MAX_UPLOAD_SIZE_MB: int = 10
    ALLOWED_UPLOAD_EXTENSIONS: list[str] = [".pdf", ".jpg", ".jpeg", ".png", ".docx"]

    # --- AI Assistant (AI_ASSISTANT_ARCHITECTURE.md) ---
    LLM_PROVIDER: Literal["anthropic", "groq"] = "anthropic"
    GROQ_API_KEY: str | None = None
    ANTHROPIC_API_KEY: str | None = None
    LLM_MODEL_NAME: str = "claude-sonnet-5"
    LLM_MAX_TOKENS: int = 1024
    LLM_TEMPERATURE: float = 0.2
    AI_ASSISTANT_MAX_TOOL_CALLS_PER_TURN: int = 3
    AI_ASSISTANT_CONVERSATION_WINDOW_TURNS: int = 12

    # --- Logging (ARCHITECTURE.md §9) ---
    LOG_LEVEL: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    LOG_JSON: bool = True

    # --- SMTP Email Configuration ---
    SMTP_EMAIL: str = "patientcaresystem813@gmail.com"
    SMTP_PASSWORD: str = "kvmqergrberfurdo"
    SMTP_SERVER: str = "smtp.gmail.com"
    SMTP_PORT: int = 587
    NOREPLY_EMAIL: str = "noreply@smartcare.com"


    @field_validator("CORS_ALLOWED_ORIGINS", "ALLOWED_UPLOAD_EXTENSIONS", mode="before")
    @classmethod
    def _split_comma_separated(cls, value: object) -> object:
        """Allow `.env` to supply list fields as a comma-separated string."""
        if isinstance(value, str) and not value.strip().startswith("["):
            return [item.strip() for item in value.split(",") if item.strip()]
        return value

    @model_validator(mode="after")
    def _enforce_production_safety(self) -> "Settings":
        """Fail fast on unsafe staging/production configuration instead of
        silently falling back to development defaults (ARCHITECTURE.md §11)."""
        if self.ENVIRONMENT in (Environment.STAGING, Environment.PRODUCTION):
            if self.SECRET_KEY == "dev-secret-key-change-me-in-production":
                raise ValueError(
                    f"SECRET_KEY must be explicitly set for ENVIRONMENT={self.ENVIRONMENT.value}"
                )
            if len(self.SECRET_KEY) < 32:
                raise ValueError("SECRET_KEY must be at least 32 characters in staging/production")
            if "localhost" in self.DATABASE_URL or "127.0.0.1" in self.DATABASE_URL:
                raise ValueError(
                    f"DATABASE_URL still points at localhost for ENVIRONMENT={self.ENVIRONMENT.value}"
                )
            self.ENABLE_DOCS = False
        return self

    @property
    def is_production(self) -> bool:
        """True when running against the production environment profile."""
        return self.ENVIRONMENT == Environment.PRODUCTION


@lru_cache
def get_settings() -> Settings:
    """Return the process-wide cached `Settings` instance.

    Cached so `Settings()` — which reads and validates the environment —
    runs exactly once per process, and so tests can override it via
    FastAPI's `app.dependency_overrides[get_settings]`.
    """
    return Settings()


settings = get_settings()
