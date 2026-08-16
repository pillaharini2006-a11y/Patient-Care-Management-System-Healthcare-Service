"""AI Assistant endpoints (Module 18). Rate-limited more tightly than
general API traffic (`RATE_LIMIT_AI_ASSISTANT_PER_MINUTE`) since each turn
can trigger multiple LLM calls.

No `from __future__ import annotations` here (deliberately, unlike most
other files in this codebase) — combined with slowapi's `@limiter.limit()`
decorator, deferred string annotations break FastAPI's forward-ref
resolution for the request body type at startup (`PydanticUndefinedAnnotation:
name 'ChatSendRequest' is not defined`). Same root cause and fix as
`app/api/v1/endpoints/auth.py`, the only other rate-limited router.
"""

from fastapi import APIRouter, Depends, File, Request, UploadFile

from app.api.v1.deps import get_chat_service, get_current_user
from app.core.config import get_settings
from app.middleware.rate_limit import limiter
from app.models.user import User
from app.schemas.auth import MessageResponse
from app.schemas.chat import ChatAudioResponse, ChatMessageOut, ChatSendRequest, ChatSendResponse
from app.services.chat_service import ChatService

router = APIRouter(prefix="/chatbot", tags=["chatbot"])
_settings = get_settings()


@router.post("/message", response_model=ChatSendResponse)
@limiter.limit(f"{_settings.RATE_LIMIT_AI_ASSISTANT_PER_MINUTE}/minute")
def send_message(
    request: Request,
    payload: ChatSendRequest,
    current_user: User = Depends(get_current_user),
    service: ChatService = Depends(get_chat_service),
) -> ChatSendResponse:
    """Send a message to the AI assistant and get its reply (one turn, non-streaming)."""
    return ChatSendResponse(reply=service.send_message(payload.message, current_user=current_user))


@router.post("/audio-message", response_model=ChatAudioResponse)
@limiter.limit(f"{_settings.RATE_LIMIT_AI_ASSISTANT_PER_MINUTE}/minute")
def send_audio_message(
    request: Request,
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    service: ChatService = Depends(get_chat_service),
) -> ChatAudioResponse:
    """Upload an audio clip, transcribe it, and process the conversational turn."""
    audio_bytes = file.file.read()
    result = service.transcribe_and_send_message(audio_bytes, filename=file.filename or "audio.wav", current_user=current_user)
    return ChatAudioResponse(transcription=result["transcription"], reply=result["reply"])


@router.post("/new-conversation", response_model=MessageResponse)
def start_new_conversation(
    current_user: User = Depends(get_current_user),
    service: ChatService = Depends(get_chat_service),
) -> MessageResponse:
    """Deactivate the caller's current conversation and start a fresh one.

    Called by the frontend once per browser session (login/refresh) so
    each new session starts with a clean thread instead of resuming
    wherever the last session left off — old conversations are kept
    (never deleted) for the compliance/audit trail, just no longer
    resumed by default. Returns a body (not a bare 204) since the
    frontend's shared HTTP client always parses a JSON response.
    """
    service.start_new_conversation(current_user=current_user)
    return MessageResponse(message="Started a new conversation.")


@router.get("/history", response_model=list[ChatMessageOut])
def get_history(
    limit: int = 50,
    current_user: User = Depends(get_current_user),
    service: ChatService = Depends(get_chat_service),
) -> list[ChatMessageOut]:
    """Fetch the caller's own recent conversation history."""
    return [ChatMessageOut.from_model(m) for m in service.get_history(current_user=current_user, limit=limit)]
