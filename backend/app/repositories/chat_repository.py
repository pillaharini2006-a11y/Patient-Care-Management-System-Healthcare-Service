"""Data access for `ChatConversation`/`ChatMessage` (Module 18).

The chatbot's *only* durable state (conversation continuity, audit trail
of what was said) — never a source of clinical facts. See
`docs/AI_ASSISTANT_ARCHITECTURE.md` §9's "long-term memory is for
continuity/compliance, not facts" rule, which `ChatService` enforces by
never reading these rows back into a tool result, only into the LLM's
prompt window.
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import joinedload

from app.models.chat import ChatConversation, ChatMessage
from app.models.enums import ChatSenderType
from app.repositories.base import BaseRepository


class ChatConversationRepository(BaseRepository[ChatConversation]):
    model = ChatConversation

    def get_or_create_active(self, *, user_id: int) -> ChatConversation:
        stmt = (
            select(ChatConversation)
            .where(ChatConversation.user_id == user_id, ChatConversation.is_active.is_(True))
            .order_by(ChatConversation.started_at.desc())
            .limit(1)
        )
        conversation = self.db.execute(stmt).scalar_one_or_none()
        if conversation is not None:
            return conversation
        return self.create(ChatConversation(user_id=user_id))

    def touch(self, conversation: ChatConversation) -> None:
        conversation.last_message_at = datetime.now(timezone.utc)
        self.db.flush()

    def start_new(self, *, user_id: int) -> ChatConversation:
        """Deactivate every currently-active conversation for this user and
        start a fresh one.

        Old conversations/messages are never deleted (compliance/audit
        trail — see this module's docstring) — `is_active=False` just
        means `get_or_create_active` will no longer resume them. Backs the
        frontend's "start fresh on every login/page load" behavior
        (`app/ai/prompts.py`'s conversation-memory design is unchanged
        *within* one active conversation; this only controls when a new
        one starts).
        """
        stmt = select(ChatConversation).where(
            ChatConversation.user_id == user_id, ChatConversation.is_active.is_(True)
        )
        for conversation in self.db.execute(stmt).scalars().all():
            conversation.is_active = False
        self.db.flush()
        return self.create(ChatConversation(user_id=user_id))


class ChatMessageRepository(BaseRepository[ChatMessage]):
    model = ChatMessage

    def append(
        self,
        *,
        conversation_id: int,
        sender: ChatSenderType,
        content: str,
        model_name: str | None = None,
        tokens_used: int | None = None,
    ) -> ChatMessage:
        return self.create(
            ChatMessage(
                conversation_id=conversation_id,
                sender=sender,
                content=content,
                model_name=model_name,
                tokens_used=tokens_used,
            )
        )

    def windowed_history(self, *, conversation_id: int, turns: int) -> list[ChatMessage]:
        """The most recent `turns` messages, oldest-first (ready to feed the LLM)."""
        stmt = (
            select(ChatMessage)
            .where(ChatMessage.conversation_id == conversation_id)
            .order_by(ChatMessage.created_at.desc())
            .limit(turns)
        )
        rows = list(self.db.execute(stmt).scalars().all())
        return list(reversed(rows))
