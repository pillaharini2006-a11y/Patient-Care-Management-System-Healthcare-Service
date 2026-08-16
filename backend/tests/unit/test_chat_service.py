"""Unit tests for ChatService — LangGraph itself is mocked (no live LLM
call/API key needed); verifies conversation persistence and the
LLM-failure-never-leaks-raw-exception contract."""

from __future__ import annotations

import uuid as uuid_pkg
from unittest.mock import MagicMock, patch

import pytest
from langchain_core.messages import AIMessage

from app.core.config import Settings
from app.core.exceptions import ExternalServiceError
from app.models.chat import ChatConversation
from app.models.enums import ChatSenderType, UserRole
from app.models.user import User
from app.services.chat_service import ChatService


def _user(*, id: int, role: UserRole = UserRole.patient) -> User:
    u = User(full_name="Test", username=f"u{id}", email=f"u{id}@x.com", hashed_password="x", role=role, is_active=True)
    u.id = id
    u.uuid = uuid_pkg.uuid4()
    return u


def _conversation(*, id: int, user_id: int) -> ChatConversation:
    c = ChatConversation(user_id=user_id)
    c.id = id
    return c


@pytest.fixture
def repos() -> dict[str, MagicMock]:
    return {"conversations": MagicMock(), "messages": MagicMock()}


@pytest.fixture
def service(repos: dict[str, MagicMock]) -> ChatService:
    settings = Settings(
        SECRET_KEY="test-secret-key-for-unit-tests-only-not-for-production-use",
        ANTHROPIC_API_KEY="test-key",
        AI_ASSISTANT_CONVERSATION_WINDOW_TURNS=12,
    )
    return ChatService(
        conversation_repository=repos["conversations"],
        message_repository=repos["messages"],
        doctor_service=MagicMock(),
        appointment_service=MagicMock(),
        medical_record_service=MagicMock(),
        prescription_service=MagicMock(),
        health_metric_service=MagicMock(),
        analytics_service=MagicMock(),
        settings=settings,
    )


class TestSendMessage:
    def test_persists_user_and_assistant_messages_on_success(self, service: ChatService, repos: dict[str, MagicMock]) -> None:
        user = _user(id=1)
        conversation = _conversation(id=1, user_id=1)
        repos["conversations"].get_or_create_active.return_value = conversation
        repos["messages"].windowed_history.return_value = []

        fake_graph = MagicMock()
        fake_graph.invoke.return_value = {"messages": [AIMessage(content="Here are your appointments.")]}

        with patch("app.services.chat_service.build_graph", return_value=fake_graph):
            reply = service.send_message("What are my appointments?", current_user=user)

        assert reply == "Here are your appointments."
        assert repos["messages"].append.call_count == 2
        first_call = repos["messages"].append.call_args_list[0]
        assert first_call.kwargs["sender"] == ChatSenderType.user
        second_call = repos["messages"].append.call_args_list[1]
        assert second_call.kwargs["sender"] == ChatSenderType.assistant
        repos["conversations"].db.commit.assert_called_once()

    def test_llm_failure_uses_smart_fallback_reply(
        self, service: ChatService, repos: dict[str, MagicMock]
    ) -> None:
        user = _user(id=1)
        conversation = _conversation(id=1, user_id=1)
        repos["conversations"].get_or_create_active.return_value = conversation
        repos["messages"].windowed_history.return_value = []
        service._services.appointment_service.list_my_appointments_as_patient.return_value = ([], 0)

        with patch("app.services.chat_service.build_graph", side_effect=RuntimeError("connection refused")):
            reply = service.send_message("What appointments do I have?", current_user=user)

        assert "no scheduled appointments" in reply.lower()
        assert repos["messages"].append.call_count == 2
        repos["conversations"].db.commit.assert_called_once()

    def test_missing_api_key_uses_smart_fallback_reply(
        self, repos: dict[str, MagicMock]
    ) -> None:
        settings = Settings(
            _env_file=None,
            SECRET_KEY="test-secret-key-for-unit-tests-only-not-for-production-use",
            LLM_PROVIDER="anthropic",
            ANTHROPIC_API_KEY=None,
            GROQ_API_KEY=None,
        )
        service = ChatService(
            conversation_repository=repos["conversations"],
            message_repository=repos["messages"],
            doctor_service=MagicMock(),
            appointment_service=MagicMock(),
            medical_record_service=MagicMock(),
            prescription_service=MagicMock(),
            health_metric_service=MagicMock(),
            analytics_service=MagicMock(),
            settings=settings,
        )
        user = _user(id=1)
        conversation = _conversation(id=1, user_id=1)
        repos["conversations"].get_or_create_active.return_value = conversation
        repos["messages"].windowed_history.return_value = []
        service._services.prescription_service.list_my_prescriptions.return_value = ([], 0)

        with patch("app.services.chat_service.build_graph") as mock_build_graph:
            reply = service.send_message("Show my prescriptions", current_user=user)
            mock_build_graph.assert_not_called()

        assert "no active or past prescriptions" in reply.lower()
        assert repos["messages"].append.call_count == 2

    def test_llm_failure_raises_external_service_error_when_fallback_unavailable(
        self, service: ChatService, repos: dict[str, MagicMock]
    ) -> None:
        user = _user(id=1)
        conversation = _conversation(id=1, user_id=1)
        repos["conversations"].get_or_create_active.return_value = conversation
        repos["messages"].windowed_history.return_value = []

        with patch("app.services.chat_service.build_graph", side_effect=RuntimeError("connection refused")):
            with patch.object(service, "_smart_fallback_reply", return_value=None):
                with pytest.raises(ExternalServiceError, match="connection issues"):
                    service.send_message("XYZ Unknown Query", current_user=user)



class TestStartNewConversation:
    def test_delegates_to_the_repository_and_commits(self, service: ChatService, repos: dict[str, MagicMock]) -> None:
        user = _user(id=1)

        service.start_new_conversation(current_user=user)

        repos["conversations"].start_new.assert_called_once_with(user_id=1)
        repos["conversations"].db.commit.assert_called_once()


class TestTranscribeAndSendMessage:
    def test_transcribes_audio_and_sends_message(self, service: ChatService) -> None:
        user = _user(id=1)
        with patch.object(service, "transcribe_audio", return_value="What are my appointments?"):
            with patch.object(service, "send_message", return_value="You have 1 appointment today."):
                res = service.transcribe_and_send_message(b"fake_audio_bytes", "test.wav", current_user=user)

        assert res == {"transcription": "What are my appointments?", "reply": "You have 1 appointment today."}

    def test_raises_external_service_error_if_transcription_empty(self, service: ChatService) -> None:
        user = _user(id=1)
        with patch.object(service, "transcribe_audio", return_value=""):
            with pytest.raises(ExternalServiceError, match="No speech could be recognized"):
                service.transcribe_and_send_message(b"silent_audio_bytes", "test.wav", current_user=user)
