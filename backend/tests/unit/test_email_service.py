"""Unit tests for backend EmailService (app.services.email_service)."""

from unittest.mock import MagicMock, patch

from app.services.email_service import EmailService, is_valid_email


def test_is_valid_email():
    """Verify email syntax validator."""
    assert is_valid_email("doctor@smartcare.com") is True
    assert is_valid_email("dr.jane_doe@hospital.org") is True
    assert is_valid_email("notanemail") is False
    assert is_valid_email("@missing.com") is False
    assert is_valid_email("") is False


def test_send_credentials_invalid_email():
    """Verify invalid recipient email is rejected."""
    service = EmailService()
    success, msg = service.send_doctor_credentials_email(
        to_email="invalid-email",
        doctor_name="Gregory House",
        username="drhouse",
        password="Password123!",
        specialization="Diagnostics",
    )
    assert success is False
    assert "Invalid doctor email address" in msg


def test_send_credentials_unconfigured_smtp():
    """Verify failure message when SMTP credentials are unconfigured/placeholders."""
    with patch("app.services.email_service.settings") as mock_settings:
        mock_settings.SMTP_EMAIL = ""
        mock_settings.SMTP_PASSWORD = ""
        service = EmailService()
        success, msg = service.send_doctor_credentials_email(
            to_email="doctor@example.com",
            doctor_name="Gregory House",
            username="drhouse",
            password="Password123!",
            specialization="Diagnostics",
        )
        assert success is False
        assert "SMTP credentials not configured" in msg


@patch("smtplib.SMTP")
def test_send_credentials_email_success(mock_smtp):
    """Verify successful SMTP credentials email dispatch."""
    instance = MagicMock()
    mock_smtp.return_value.__enter__.return_value = instance

    with patch("app.services.email_service.settings") as mock_settings:
        mock_settings.SMTP_EMAIL = "admin@smartcare.com"
        mock_settings.SMTP_PASSWORD = "secretpassword"
        mock_settings.SMTP_SERVER = "smtp.gmail.com"
        mock_settings.SMTP_PORT = 587
        mock_settings.NOREPLY_EMAIL = "noreply@smartcare.com"

        service = EmailService()
        success, msg = service.send_doctor_credentials_email(
            to_email="doctor@example.com",
            doctor_name="Gregory House",
            username="drhouse",
            password="Password123!",
            specialization="Diagnostics",
        )

        assert success is True
        assert "successfully delivered to doctor@example.com" in msg
        instance.starttls.assert_called_once()
        instance.login.assert_called_once_with("admin@smartcare.com", "secretpassword")
        instance.send_message.assert_called_once()


@patch("smtplib.SMTP")
def test_smtp_diagnostic_connection(mock_smtp):
    """Verify test_smtp_connection diagnostic method."""
    instance = MagicMock()
    mock_smtp.return_value.__enter__.return_value = instance

    with patch("app.services.email_service.settings") as mock_settings:
        mock_settings.SMTP_EMAIL = "admin@smartcare.com"
        mock_settings.SMTP_PASSWORD = "secretpassword"
        mock_settings.SMTP_SERVER = "smtp.gmail.com"
        mock_settings.SMTP_PORT = 587

        service = EmailService()
        success, msg = service.test_smtp_connection(target_email="test@example.com")

        assert success is True
        assert "SMTP Authentication successful" in msg
        instance.starttls.assert_called_once()
        instance.login.assert_called_once_with("admin@smartcare.com", "secretpassword")
        instance.send_message.assert_called_once()
