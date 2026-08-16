"""Unit tests for app.core.security — pure functions, no database required."""

from __future__ import annotations

import pytest

from app.core.exceptions import AuthenticationError
from app.core.security import (
    create_access_token,
    decode_access_token,
    generate_opaque_token,
    hash_password,
    hash_token,
    verify_password,
)


class TestPasswordHashing:
    """hash_password / verify_password."""

    def test_hash_password_does_not_return_the_plaintext(self) -> None:
        hashed = hash_password("CorrectHorse123")
        assert hashed != "CorrectHorse123"
        assert hashed.startswith("$2b$")

    def test_verify_password_accepts_the_correct_password(self) -> None:
        hashed = hash_password("CorrectHorse123")
        assert verify_password("CorrectHorse123", hashed) is True

    def test_verify_password_rejects_an_incorrect_password(self) -> None:
        hashed = hash_password("CorrectHorse123")
        assert verify_password("WrongPassword456", hashed) is False

    def test_hash_password_is_salted_and_nondeterministic(self) -> None:
        first = hash_password("SamePassword1")
        second = hash_password("SamePassword1")
        assert first != second
        assert verify_password("SamePassword1", first)
        assert verify_password("SamePassword1", second)


class TestOpaqueTokens:
    """generate_opaque_token / hash_token — used for refresh + reset tokens."""

    def test_generate_opaque_token_returns_unique_high_entropy_values(self) -> None:
        first = generate_opaque_token()
        second = generate_opaque_token()
        assert first != second
        assert len(first) > 32

    def test_hash_token_is_deterministic(self) -> None:
        token = generate_opaque_token()
        assert hash_token(token) == hash_token(token)

    def test_hash_token_differs_for_different_tokens(self) -> None:
        assert hash_token("token-a") != hash_token("token-b")

    def test_hash_token_never_equals_the_raw_token(self) -> None:
        token = generate_opaque_token()
        assert hash_token(token) != token


class TestAccessTokens:
    """create_access_token / decode_access_token round trip and failure modes."""

    def test_round_trip_recovers_the_original_claims(self, settings) -> None:
        token = create_access_token(user_id=42, role="patient", settings=settings)
        payload = decode_access_token(token, settings=settings)
        assert payload.user_id == 42
        assert payload.role == "patient"
        assert payload.jti

    def test_two_tokens_for_the_same_user_have_different_jti(self, settings) -> None:
        first = decode_access_token(create_access_token(user_id=1, role="admin", settings=settings), settings=settings)
        second = decode_access_token(create_access_token(user_id=1, role="admin", settings=settings), settings=settings)
        assert first.jti != second.jti

    def test_decode_rejects_a_tampered_signature(self, settings) -> None:
        token = create_access_token(user_id=1, role="admin", settings=settings)
        tampered = token[:-4] + ("0000" if not token.endswith("0000") else "1111")
        with pytest.raises(AuthenticationError):
            decode_access_token(tampered, settings=settings)

    def test_decode_rejects_a_token_signed_with_a_different_secret(self, settings) -> None:
        token = create_access_token(user_id=1, role="admin", settings=settings)
        other_settings = settings.model_copy(update={"SECRET_KEY": "a-totally-different-secret-key-value-here"})
        with pytest.raises(AuthenticationError):
            decode_access_token(token, settings=other_settings)

    def test_decode_rejects_an_expired_token(self, settings) -> None:
        expired_settings = settings.model_copy(update={"ACCESS_TOKEN_EXPIRE_MINUTES": -1})
        token = create_access_token(user_id=1, role="patient", settings=expired_settings)
        with pytest.raises(AuthenticationError):
            decode_access_token(token, settings=settings)

    def test_decode_rejects_malformed_input(self, settings) -> None:
        with pytest.raises(AuthenticationError):
            decode_access_token("not-a-jwt-at-all", settings=settings)
