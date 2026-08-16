"""Dedicated backend email service module (ARCHITECTURE.md / Email System).

Provides secure SMTP email delivery and doctor credential notification.
Reads configuration dynamically from `app.core.config.settings`
(which loads environment variables: `SMTP_EMAIL`, `SMTP_PASSWORD`,
`SMTP_SERVER`, `SMTP_PORT`, `NOREPLY_EMAIL`).
"""

from __future__ import annotations

import re
import smtplib
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

from app.core.config import settings
from app.core.logging import get_logger


logger = get_logger(__name__)


def is_valid_email(email: str) -> bool:
    """Validate email syntax against standard regex pattern.

    Args:
        email: The email string to check.

    Returns:
        True if valid syntax, False otherwise.
    """
    if not email or not isinstance(email, str):
        return False
    pattern = r"^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$"
    return bool(re.match(pattern, email.strip()))


class EmailService:
    """Backend service for SMTP email dispatch and template formatting."""

    def __init__(self) -> None:
        """Initialize the EmailService using process settings."""
        self._sender_email = (settings.SMTP_EMAIL or "").strip()
        self._sender_password = (settings.SMTP_PASSWORD or "").strip()
        self._smtp_server = (settings.SMTP_SERVER or "smtp.gmail.com").strip()
        self._smtp_port = settings.SMTP_PORT or 587
        self._noreply_email = (settings.NOREPLY_EMAIL or "noreply@smartcare.com").strip()

    def test_smtp_connection(self, target_email: str | None = None) -> tuple[bool, str]:
        """Test SMTP server connectivity, authentication, and optional test dispatch.

        Args:
            target_email: Optional recipient address for test email dispatch.

        Returns:
            Tuple of (success: bool, detail_message: str).
        """
        placeholders = {"", "your_16_digit_app_password", "your-app-password"}
        if not self._sender_email or not self._sender_password or self._sender_password.lower() in placeholders:
            msg = "SMTP credentials not configured. Please set SMTP_EMAIL and SMTP_PASSWORD in environment variables."
            logger.warning("smtp_test_failed_missing_credentials")
            return False, msg

        try:
            if self._smtp_port == 465:
                with smtplib.SMTP_SSL(self._smtp_server, self._smtp_port, timeout=15) as server:
                    server.login(self._sender_email, self._sender_password)
                    if target_email and is_valid_email(target_email):
                        test_msg = EmailMessage()
                        test_msg["Subject"] = "SmartCare System – Backend SMTP Diagnostic Test"
                        test_msg["From"] = f"SmartCare System <{self._sender_email}>"
                        test_msg["To"] = target_email.strip()
                        test_msg.set_content("This is an automated backend diagnostic test email from SmartCare System.")
                        server.send_message(test_msg)
                        return True, f"SMTP Authentication successful! Diagnostic email delivered to {target_email}."
                    return True, f"SMTP Connection & Authentication successful for {self._sender_email}."
            else:
                with smtplib.SMTP(self._smtp_server, self._smtp_port, timeout=15) as server:
                    server.starttls()
                    server.login(self._sender_email, self._sender_password)
                    if target_email and is_valid_email(target_email):
                        test_msg = EmailMessage()
                        test_msg["Subject"] = "SmartCare System – Backend SMTP Diagnostic Test"
                        test_msg["From"] = f"SmartCare System <{self._sender_email}>"
                        test_msg["To"] = target_email.strip()
                        test_msg.set_content("This is an automated backend diagnostic test email from SmartCare System.")
                        server.send_message(test_msg)
                        return True, f"SMTP Authentication successful! Diagnostic email delivered to {target_email}."
                    return True, f"SMTP Connection & Authentication successful for {self._sender_email}."
        except Exception as exc:
            logger.error("smtp_test_connection_failed", error=str(exc))
            return False, f"SMTP Connection failed: {exc}"

    def send_doctor_credentials_email(
        self,
        *,
        to_email: str,
        doctor_name: str,
        username: str,
        password: str,
        specialization: str,
        department: str | None = None,
    ) -> tuple[bool, str]:
        """Format and send doctor login credentials via SMTP (HTML + Plain text).

        Args:
            to_email: Recipient doctor's email address.
            doctor_name: Full name of the doctor.
            username: Assigned login username.
            password: Assigned login password.
            specialization: Doctor's specialization.
            department: Optional department name.

        Returns:
            Tuple of (success: bool, message: str).
        """
        if not is_valid_email(to_email):
            logger.warning("send_credentials_invalid_email", recipient=to_email)
            return False, f"Invalid doctor email address: '{to_email}'."

        placeholders = {"", "your_16_digit_app_password", "your-app-password"}
        if not self._sender_email or not self._sender_password or self._sender_password.lower() in placeholders:
            logger.warning("send_credentials_unconfigured_smtp")
            return (
                False,
                "SMTP credentials not configured. Please set SMTP_EMAIL and SMTP_PASSWORD in environment variables.",
            )

        clean_target = to_email.strip()

        dept_display = department if department else (specialization or "General")
        domain_part = self._sender_email.split("@")[-1] if "@" in self._sender_email else "gmail.com"


        msg = EmailMessage()
        msg["Subject"] = "Your Doctor Portal Credentials – SmartCare System"
        msg["From"] = f"SmartCare System <{self._sender_email}>"
        msg["To"] = clean_target
        msg["Reply-To"] = f"SmartCare Support <{self._sender_email}>"
        msg["Date"] = formatdate(localtime=True)
        msg["Message-ID"] = make_msgid(domain=domain_part)
        msg["X-Mailer"] = "SmartCare System Mailer v1.0"
        msg["Auto-Submitted"] = "auto-generated"


        plain_text = f"""Dear Dr. {doctor_name},

Your doctor account for the SmartCare Patient Care Management System has been successfully created by the Administrator.

Your login credentials for the Doctor Portal are:
--------------------------------------------------
Username: {username}
Password: {password}
Specialization: {specialization}
Department: {dept_display}
Portal URL: http://localhost:8501
--------------------------------------------------

SECURITY NOTICE:
Please do not share these login credentials with anyone. For security reasons, please log in to the portal and update your password immediately upon your first sign in.

*** THIS IS AN AUTOMATED SYSTEM NOTIFICATION ***
Do not reply directly to this email address. If you need assistance, please contact your System Administrator directly.

Regards,
SmartCare System Administration
"""
        msg.set_content(plain_text)

        html_body = f"""<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <style>
        body {{ font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif; line-height: 1.6; color: #1e293b; background-color: #f8fafc; margin: 0; padding: 20px; }}
        .container {{ max-width: 600px; margin: 0 auto; background: #ffffff; border-radius: 12px; border: 1px solid #e2e8f0; box-shadow: 0 4px 6px -1px rgba(0, 0, 0, 0.1); overflow: hidden; }}
        .header {{ background: #1e40af; color: #ffffff; padding: 24px; text-align: center; }}
        .header h1 {{ margin: 0; font-size: 22px; font-weight: 600; }}
        .content {{ padding: 32px; }}
        .cred-card {{ background: #f1f5f9; border-left: 4px solid #1e40af; padding: 20px; border-radius: 8px; margin: 24px 0; }}
        .cred-row {{ margin-bottom: 12px; }}
        .cred-label {{ font-size: 12px; font-weight: 700; color: #64748b; text-transform: uppercase; letter-spacing: 0.5px; }}
        .cred-val {{ font-size: 16px; font-weight: 600; color: #0f172a; margin-top: 2px; }}
        .security-alert {{ background: #fef2f2; border: 1px solid #fecaca; color: #991b1b; padding: 14px 16px; border-radius: 8px; font-size: 14px; margin: 20px 0; font-weight: 500; }}
        .footer {{ background: #f8fafc; padding: 20px 32px; font-size: 13px; color: #64748b; border-top: 1px solid #e2e8f0; text-align: center; }}
        .badge {{ display: inline-block; background: #dbeafe; color: #1e40af; padding: 2px 8px; border-radius: 12px; font-size: 12px; font-weight: 600; }}
    </style>
</head>
<body>
    <div class="container">
        <div class="header">
            <h1>SmartCare Patient Care Management System</h1>
        </div>
        <div class="content">
            <h2>Welcome, Dr. {doctor_name}!</h2>
            <p>Your official doctor portal account has been created by the System Administrator. Below are your assigned account login credentials:</p>
            
            <div class="cred-card">
                <div class="cred-row">
                    <div class="cred-label">Username</div>
                    <div class="cred-val"><code>{username}</code></div>
                </div>
                <div class="cred-row">
                    <div class="cred-label">Password</div>
                    <div class="cred-val"><code>{password}</code></div>
                </div>
                <div class="cred-row">
                    <div class="cred-label">Specialization & Department</div>
                    <div class="cred-val">{specialization} <span class="badge">{dept_display}</span></div>
                </div>
            </div>

            <div class="security-alert">
                🔒 <strong>Security Warning:</strong> Please do not share these login credentials with anyone. Log in to the Doctor Portal and change your password upon your first sign in.
            </div>

            <p>You can access the portal to view appointments, manage prescriptions, and review patient medical records.</p>
        </div>
        <div class="footer">
            <p><strong>Note:</strong> This is an automated email notification. Please do not reply directly to this email.</p>
            <p>&copy; SmartCare System Administration</p>
        </div>
    </div>
</body>
</html>
"""
        msg.add_alternative(html_body, subtype="html")

        try:
            if self._smtp_port == 465:
                with smtplib.SMTP_SSL(self._smtp_server, self._smtp_port, timeout=15) as server:
                    server.login(self._sender_email, self._sender_password)
                    server.send_message(msg)
            else:
                with smtplib.SMTP(self._smtp_server, self._smtp_port, timeout=15) as server:
                    server.starttls()
                    server.login(self._sender_email, self._sender_password)
                    server.send_message(msg)

            logger.info("send_credentials_email_success", recipient=clean_target, doctor=doctor_name)
            return True, f"Credentials email successfully delivered to {clean_target}."
        except Exception as exc:
            logger.error("send_credentials_email_failed", recipient=clean_target, error=str(exc))
            return False, f"Failed to send email to {clean_target}: {exc}"
