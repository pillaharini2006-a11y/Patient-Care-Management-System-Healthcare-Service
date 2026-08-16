"""AI Assistant chat DTOs (Module 18)."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models.chat import ChatMessage
from app.models.enums import ChatSenderType


class ChatSendRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)


class ChatMessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    sender: ChatSenderType
    content: str
    created_at: datetime

    @classmethod
    def from_model(cls, message: ChatMessage) -> "ChatMessageOut":
        return cls(sender=message.sender, content=message.content, created_at=message.created_at)


class ChatSendResponse(BaseModel):
    reply: str


class ChatAudioResponse(BaseModel):
    transcription: str
    reply: str
