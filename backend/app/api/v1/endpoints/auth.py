"""Authentication endpoints (BACKEND_ARCHITECTURE.md §8 — thin routers).

Every handler parses/validates the request, resolves its dependencies, and
calls exactly one `AuthService` method — no business logic, no repository
or `core.security` usage here.
"""

from fastapi import APIRouter, Depends, Request, status

from app.api.v1.deps import get_auth_service, get_current_user
from app.core.config import get_settings
from app.middleware.rate_limit import limiter
from app.models.user import User
from app.schemas.auth import (
    ChangePasswordRequest,
    LoginRequest,
    MessageResponse,
    PasswordResetConfirmRequest,
    PasswordResetRequest,
    PatientRegisterRequest,
    RefreshRequest,
    TokenResponse,
)
from app.schemas.user import UserPublic
from app.services.auth_service import AuthService

router = APIRouter(prefix="/auth", tags=["auth"])

_settings = get_settings()
_PASSWORD_RESET_MESSAGE = "If an account with that email exists, a password reset link has been sent."


def _client_ip(request: Request) -> str | None:
    """Best-effort caller IP extraction for activity logging."""
    return request.client.host if request.client else None


@router.post("/register", response_model=UserPublic, status_code=status.HTTP_201_CREATED)
@limiter.limit(f"{_settings.RATE_LIMIT_AUTH_PER_MINUTE}/minute")
async def register(
    request: Request,
    payload: PatientRegisterRequest,
    auth_service: AuthService = Depends(get_auth_service),
) -> UserPublic:
    """Self-register a new patient account.

    Args:
        request: Required by the rate-limit decorator.
        payload: Validated registration details.
        auth_service: Injected authentication service.

    Returns:
        The newly created account's public profile.
    """
    user = auth_service.register_patient(payload)
    return UserPublic.from_model(user)


@router.post("/login", response_model=TokenResponse)
@limiter.limit(f"{_settings.RATE_LIMIT_AUTH_PER_MINUTE}/minute")
async def login(
    request: Request,
    payload: LoginRequest,
    auth_service: AuthService = Depends(get_auth_service),
) -> TokenResponse:
    """Authenticate with username/password and receive a token pair.

    Args:
        request: Used for rate limiting and to record the caller's IP/user agent.
        payload: Submitted credentials.
        auth_service: Injected authentication service.

    Returns:
        A fresh access/refresh token pair.
    """
    return auth_service.login(
        username=payload.username,
        password=payload.password,
        remember_me=payload.remember_me,
        ip_address=_client_ip(request),
        user_agent=request.headers.get("user-agent"),
    )


@router.post("/refresh", response_model=TokenResponse)
@limiter.limit(f"{_settings.RATE_LIMIT_AUTH_PER_MINUTE}/minute")
async def refresh(
    request: Request,
    payload: RefreshRequest,
    auth_service: AuthService = Depends(get_auth_service),
) -> TokenResponse:
    """Exchange a valid refresh token for a new access/refresh pair.

    Args:
        request: Used for rate limiting and to record the caller's IP/user agent.
        payload: The refresh token to rotate.
        auth_service: Injected authentication service.

    Returns:
        A newly issued token pair; the presented refresh token is revoked.
    """
    return auth_service.refresh(
        raw_refresh_token=payload.refresh_token,
        ip_address=_client_ip(request),
        user_agent=request.headers.get("user-agent"),
    )


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    payload: RefreshRequest,
    current_user: User = Depends(get_current_user),
    auth_service: AuthService = Depends(get_auth_service),
) -> None:
    """End the current session by revoking its refresh token.

    Args:
        payload: The refresh token identifying the session to end.
        current_user: The authenticated caller.
        auth_service: Injected authentication service.
    """
    auth_service.logout(current_user=current_user, raw_refresh_token=payload.refresh_token)


@router.post("/logout-all", response_model=MessageResponse)
async def logout_all(
    current_user: User = Depends(get_current_user),
    auth_service: AuthService = Depends(get_auth_service),
) -> MessageResponse:
    """End every active session for the current user.

    Args:
        current_user: The authenticated caller.
        auth_service: Injected authentication service.

    Returns:
        A confirmation message including the number of sessions revoked.
    """
    revoked_count = auth_service.logout_all(current_user=current_user)
    return MessageResponse(message=f"Signed out of {revoked_count} active session(s).")


@router.post("/change-password", response_model=MessageResponse)
async def change_password(
    payload: ChangePasswordRequest,
    current_user: User = Depends(get_current_user),
    auth_service: AuthService = Depends(get_auth_service),
) -> MessageResponse:
    """Change the authenticated user's password.

    Args:
        payload: Current and new password.
        current_user: The authenticated caller.
        auth_service: Injected authentication service.

    Returns:
        A confirmation message.
    """
    auth_service.change_password(
        current_user=current_user,
        current_password=payload.current_password,
        new_password=payload.new_password,
    )
    return MessageResponse(message="Password changed successfully. Please log in again on other devices.")


@router.post("/password-reset/request", response_model=MessageResponse)
@limiter.limit(f"{_settings.RATE_LIMIT_AUTH_PER_MINUTE}/minute")
async def request_password_reset(
    request: Request,
    payload: PasswordResetRequest,
    auth_service: AuthService = Depends(get_auth_service),
) -> MessageResponse:
    """Request a password-reset token for an email address.

    Always returns the same generic message, whether or not the email is
    registered, to avoid leaking account existence.

    Args:
        request: Required by the rate-limit decorator.
        payload: The email address to send a reset token to.
        auth_service: Injected authentication service.

    Returns:
        A generic confirmation message.
    """
    auth_service.request_password_reset(email=payload.email)
    return MessageResponse(message=_PASSWORD_RESET_MESSAGE)


@router.post("/password-reset/confirm", response_model=MessageResponse)
@limiter.limit(f"{_settings.RATE_LIMIT_AUTH_PER_MINUTE}/minute")
async def confirm_password_reset(
    request: Request,
    payload: PasswordResetConfirmRequest,
    auth_service: AuthService = Depends(get_auth_service),
) -> MessageResponse:
    """Confirm a password reset using a previously issued token.

    Args:
        request: Required by the rate-limit decorator.
        payload: The reset token and new password.
        auth_service: Injected authentication service.

    Returns:
        A confirmation message.
    """
    auth_service.confirm_password_reset(raw_token=payload.token, new_password=payload.new_password)
    return MessageResponse(message="Password has been reset. Please log in with your new password.")


@router.get("/me", response_model=UserPublic)
async def get_current_user_profile(current_user: User = Depends(get_current_user)) -> UserPublic:
    """Return the authenticated user's own profile.

    Args:
        current_user: The authenticated caller.

    Returns:
        The caller's public profile.
    """
    return UserPublic.from_model(current_user)
