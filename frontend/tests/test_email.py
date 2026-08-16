"""Unit tests for frontend email utility (utils/email.py)."""

import os
from unittest.mock import MagicMock, patch

from utils.email import get_smtp_config, is_valid_email, send_doctor_credentials_email, test_smtp_connection as run_smtp_connection_test


def test_is_valid_email():
    """Verify email format validation."""
    assert is_valid_email("doctor@hospital.com") is True
    assert is_valid_email("dr.john_doe123@sub.domain.org") is True
    assert is_valid_email("plainaddress") is False
    assert is_valid_email("@missinguser.com") is False
    assert is_valid_email("user@.com") is False
    assert is_valid_email("") is False
    assert is_valid_email(None) is False


def test_get_smtp_config():
    """Verify SMTP config retrieval from environment variables."""
    with patch.dict(
        os.environ,
        {
            "SMTP_EMAIL": "admin@hospital.com",
            "SMTP_PASSWORD": "secretpassword",
            "SMTP_SERVER": "smtp.custom.com",
            "SMTP_PORT": "465",
        },
        clear=True,
    ):
        config = get_smtp_config()
        assert config["smtp_email"] == "admin@hospital.com"
        assert config["smtp_password"] == "secretpassword"
        assert config["smtp_server"] == "smtp.custom.com"
        assert config["smtp_port"] == 465


def test_send_doctor_credentials_email_invalid_recipient():
    """Verify invalid recipient email is rejected immediately."""
    success, msg = send_doctor_credentials_email(
        to_email="invalid-email",
        doctor_name="Gregory House",
        username="drhouse",
        password="password123",
        specialization="Diagnostics",
    )
    assert success is False
    assert "Invalid email address" in msg


def test_send_doctor_credentials_email_missing_credentials():
    """Verify failure message when SMTP credentials are not configured."""
    with patch.dict(os.environ, {}, clear=True):
        with patch("streamlit.secrets", {}):
            success, msg = send_doctor_credentials_email(
                to_email="doctor@example.com",
                doctor_name="Gregory House",
                username="drhouse",
                password="password123",
                specialization="Diagnostics",
            )
            assert success is False
            assert "SMTP credentials not configured" in msg


def test_send_doctor_credentials_email_secrets_file_not_found():
    """Verify robust fallback when st.secrets raises FileNotFoundError."""
    mock_secrets = MagicMock()
    mock_secrets.get.side_effect = FileNotFoundError("No secrets found.")
    with patch.dict(os.environ, {}, clear=True):
        with patch("streamlit.secrets", mock_secrets):
            config = get_smtp_config()
            assert config["smtp_email"] == ""
            assert config["smtp_password"] == ""

            success, msg = send_doctor_credentials_email(
                to_email="doctor@example.com",
                doctor_name="Gregory House",
                username="drhouse",
                password="password123",
                specialization="Diagnostics",
            )
            assert success is False
            assert "SMTP credentials not configured" in msg


@patch("smtplib.SMTP")
def test_send_doctor_credentials_email_success(mock_smtp):
    """Verify successful SMTP dispatch."""
    instance = MagicMock()
    mock_smtp.return_value.__enter__.return_value = instance

    with patch.dict(
        os.environ,
        {
            "SMTP_EMAIL": "admin@hospital.com",
            "SMTP_PASSWORD": "secretpassword",
            "SMTP_SERVER": "smtp.gmail.com",
            "SMTP_PORT": "587",
        },
    ):
        success, msg = send_doctor_credentials_email(
            to_email="doctor@example.com",
            doctor_name="Gregory House",
            username="drhouse",
            password="password123",
            specialization="Diagnostics",
        )
        assert success is True
        assert "successfully delivered" in msg
        instance.starttls.assert_called_once()
        instance.login.assert_called_once_with("admin@hospital.com", "secretpassword")
        instance.send_message.assert_called_once()


@patch("smtplib.SMTP")
def test_smtp_connection_test(mock_smtp):
    """Verify test_smtp_connection succeeds with valid credentials."""
    instance = MagicMock()
    mock_smtp.return_value.__enter__.return_value = instance

    with patch.dict(
        os.environ,
        {
            "SMTP_EMAIL": "admin@hospital.com",
            "SMTP_PASSWORD": "secretpassword",
            "SMTP_SERVER": "smtp.gmail.com",
            "SMTP_PORT": "587",
        },
    ):
        success, msg = run_smtp_connection_test(target_email="test@hospital.com")
        assert success is True
        assert "SMTP Connection & Authentication successful" in msg
        instance.starttls.assert_called_once()
        instance.login.assert_called_once_with("admin@hospital.com", "secretpassword")
        instance.send_message.assert_called_once()


