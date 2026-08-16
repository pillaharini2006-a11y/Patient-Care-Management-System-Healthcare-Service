"""Password hashing and token utilities (ARCHITECTURE.md §5, BACKEND_ARCHITECTURE.md §4).

The only module that touches cryptographic primitives directly — services
call these functions rather than importing `passlib`/`jose` themselves.
"""

from __future__ import annotations

import hashlib
import re
import secrets
from datetime import datetime, timedelta, timezone
from enum import Enum

from jose import JWTError, jwt
from passlib.context import CryptContext
from pydantic import BaseModel

from app.core.config import Settings, get_settings
from app.core.exceptions import AuthenticationError
from app.core.logging import get_logger

logger = get_logger(__name__)

_settings = get_settings()
_pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto", bcrypt__rounds=_settings.BCRYPT_ROUNDS)


class TokenType(str, Enum):
    """Discriminates JWT purpose, checked on decode so a token minted for
    one purpose can never be replayed as another."""

    ACCESS = "access"


class AccessTokenPayload(BaseModel):
    """Decoded, validated claims extracted from an access token."""

    user_id: int
    role: str
    jti: str


def validate_password_policy(password: str) -> str:
    """Enforce the shared password policy (ARCHITECTURE.md §14).

    The single source of truth for password strength rules — every schema
    that accepts a plaintext password (registration, change-password,
    password-reset-confirm, admin-account creation) calls this rather than
    duplicating the rule.

    Args:
        password: Candidate plaintext password.

    Returns:
        The same password, unchanged, if it satisfies the policy.

    Raises:
        ValueError: If the password is too short or lacks required
            character classes — surfaced by Pydantic as a 422 validation
            error before any service/repository code runs.
    """
    settings = get_settings()
    if len(password) < settings.MIN_PASSWORD_LENGTH:
        raise ValueError(f"Password must be at least {settings.MIN_PASSWORD_LENGTH} characters long")
    if not re.search(r"[A-Za-z]", password):
        raise ValueError("Password must contain at least one letter")
    if not re.search(r"\d", password):
        raise ValueError("Password must contain at least one digit")
    return password


def hash_password(plain_password: str) -> str:
    """Hash a plaintext password with bcrypt.

    Args:
        plain_password: The user-supplied plaintext password.

    Returns:
        The bcrypt hash, safe to persist in `users.hashed_password`.
    """
    return _pwd_context.hash(plain_password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Check a plaintext password against a stored bcrypt hash.

    Args:
        plain_password: Password supplied at login or password-change time.
        hashed_password: Previously stored bcrypt hash.

    Returns:
        True if the password matches the hash.
    """
    return _pwd_context.verify(plain_password, hashed_password)


def generate_opaque_token() -> str:
    """Generate a cryptographically random, URL-safe opaque token.

    Used for refresh tokens and password-reset tokens — 384 bits of
    entropy from `secrets.token_urlsafe`, rather than a signed JWT. Both
    token kinds need server-side revocation/single-use tracking via the
    `refresh_tokens`/`password_reset_tokens` tables regardless, so a
    signed-but-still-DB-checked JWT would add encoding complexity with no
    security benefit over a plain random value.

    Returns:
        A URL-safe random token string, safe to send to the client once.
    """
    return secrets.token_urlsafe(48)


def hash_token(raw_token: str) -> str:
    """Hash an opaque token for storage.

    A fast SHA-256 digest is appropriate here — unlike a human-chosen
    password, `raw_token` already has 384 bits of entropy from
    `generate_opaque_token`, so there is no brute-force risk to slow down;
    bcrypt's deliberate slowness would add latency with no security
    benefit for an already-high-entropy random value.

    Args:
        raw_token: The plaintext opaque token as issued to the client.

    Returns:
        Hex-encoded SHA-256 digest, the only form ever persisted.
    """
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def create_access_token(*, user_id: int, role: str, settings: Settings | None = None) -> str:
    """Issue a signed JWT access token.

    Args:
        user_id: Internal numeric id (`users.id`) of the authenticated user.
        role: The user's role at issuance time (`UserRole` value) — a
            claim used for UX/routing, re-validated against the database
            on every request rather than trusted as an authorization
            boundary on its own (ARCHITECTURE.md §5).
        settings: Optional settings override, for tests.

    Returns:
        An encoded, signed JWT string.
    """
    settings = settings or get_settings()
    now = datetime.now(timezone.utc)
    expire = now + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    claims = {
        "sub": str(user_id),
        "role": role,
        "jti": secrets.token_hex(16),
        "token_type": TokenType.ACCESS.value,
        "iat": now,
        "exp": expire,
    }
    return jwt.encode(claims, settings.SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def decode_access_token(token: str, *, settings: Settings | None = None) -> AccessTokenPayload:
    """Decode and validate an access token.

    Args:
        token: The encoded JWT presented by the client (bearer token).
        settings: Optional settings override, for tests.

    Returns:
        The validated token payload.

    Raises:
        AuthenticationError: If the token is malformed, expired, has an
            invalid signature, or was not issued as an access token.
    """
    settings = settings or get_settings()
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
    except JWTError as exc:
        logger.warning("access_token_decode_failed", error=str(exc))
        raise AuthenticationError("Invalid or expired access token") from exc

    if payload.get("token_type") != TokenType.ACCESS.value:
        logger.warning("access_token_wrong_type", token_type=payload.get("token_type"))
        raise AuthenticationError("Invalid token type")

    subject = payload.get("sub")
    role = payload.get("role")
    jti = payload.get("jti")
    if subject is None or role is None or jti is None:
        raise AuthenticationError("Malformed access token")

    try:
        user_id = int(subject)
    except (TypeError, ValueError) as exc:
        raise AuthenticationError("Malformed access token") from exc

    return AccessTokenPayload(user_id=user_id, role=role, jti=jti)
