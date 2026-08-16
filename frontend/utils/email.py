"""Email utility module for sending notifications and credentials.

Supports configuration via Streamlit Secrets (st.secrets) and
environment variables (os.getenv).
"""

from __future__ import annotations

import os
import re
import smtplib
from email.message import EmailMessage

import streamlit as st


from dotenv import load_dotenv

load_dotenv()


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


def get_smtp_config() -> dict[str, str | int]:
    """Retrieve SMTP configuration from Streamlit Secrets or environment variables.

    Returns:
        Dict with keys: smtp_email, smtp_password, smtp_server, smtp_port.
    """
    def safe_secret(key: str, default: str | int = "") -> str | int:
        env_val = os.getenv(key)
        if env_val is not None and env_val != "":
            return env_val
        try:
            secrets = getattr(st, "secrets", None)
            if secrets is not None and hasattr(secrets, "get"):
                sec_val = secrets.get(key, default)
                if sec_val is not None:
                    return sec_val
        except Exception:
            pass
        return default

    smtp_email = safe_secret("SMTP_EMAIL", "")
    smtp_password = safe_secret("SMTP_PASSWORD", "")
    smtp_server = safe_secret("SMTP_SERVER", "smtp.gmail.com")
    smtp_port_val = safe_secret("SMTP_PORT", 587)

    try:
        smtp_port = int(smtp_port_val)
    except (ValueError, TypeError):
        smtp_port = 587

    return {
        "smtp_email": str(smtp_email).strip(),
        "smtp_password": str(smtp_password).strip(),
        "smtp_server": str(smtp_server).strip(),
        "smtp_port": smtp_port,
    }


def test_smtp_connection(target_email: str | None = None) -> tuple[bool, str]:
    """Test SMTP connection, authentication, and optionally send a test email.

    Args:
        target_email: Optional email address to send a test message to.

    Returns:
        Tuple of (success: bool, detail_message: str).
    """
    config = get_smtp_config()
    sender_email = str(config["smtp_email"]).strip()
    sender_password = str(config["smtp_password"]).strip()
    smtp_server = str(config["smtp_server"]).strip()
    smtp_port = config["smtp_port"]

    placeholders = {"", "your_16_digit_app_password", "your-app-password"}
    if not sender_email or not sender_password or sender_password.lower() in placeholders:
        return (
            False,
            "SMTP credentials not configured. Please set SMTP_EMAIL and SMTP_PASSWORD in .env or Streamlit secrets.",
        )

    try:
        if smtp_port == 465:
            with smtplib.SMTP_SSL(smtp_server, smtp_port, timeout=15) as server:
                server.login(sender_email, sender_password)
                if target_email and is_valid_email(target_email):
                    msg = EmailMessage()
                    msg["Subject"] = "SmartCare System – SMTP Connection Test"
                    msg["From"] = f"SmartCare System <{sender_email}>"
                    msg["To"] = target_email.strip()
                    msg.set_content("This is a diagnostic test email from SmartCare Patient Care System.")
                    server.send_message(msg)
                    return True, f"SMTP Connection & Authentication successful! Test email delivered to {target_email}."
                return True, f"SMTP Connection & Authentication successful for {sender_email}!"
        else:
            with smtplib.SMTP(smtp_server, smtp_port, timeout=15) as server:
                server.starttls()
                server.login(sender_email, sender_password)
                if target_email and is_valid_email(target_email):
                    msg = EmailMessage()
                    msg["Subject"] = "SmartCare System – SMTP Connection Test"
                    msg["From"] = f"SmartCare System <{sender_email}>"
                    msg["To"] = target_email.strip()
                    msg.set_content("This is a diagnostic test email from SmartCare Patient Care System.")
                    server.send_message(msg)
                    return True, f"SMTP Connection & Authentication successful! Test email delivered to {target_email}."
                return True, f"SMTP Connection & Authentication successful for {sender_email}!"
    except Exception as exc:
        return False, f"SMTP connection failed: {exc}"


def send_doctor_credentials_email(
    to_email: str,
    doctor_name: str,
    username: str,
    password: str,
    specialization: str,
    department: str | None = None,
) -> tuple[bool, str]:
    """Send doctor account login credentials via SMTP (HTML + Plain text fallback).

    Args:
        to_email: Recipient doctor email address.
        doctor_name: Full name of the doctor.
        username: Assigned login username.
        password: Assigned login password.
        specialization: Doctor's specialization.
        department: Doctor's department (optional, defaults to specialization or General).

    Returns:
        Tuple of (success: bool, message: str).
    """
    if not is_valid_email(to_email):
        return False, "Invalid email address."

    config = get_smtp_config()
    sender_email = str(config["smtp_email"]).strip()
    sender_password = str(config["smtp_password"]).strip()
    smtp_server = str(config["smtp_server"]).strip()
    smtp_port = config["smtp_port"]

    placeholders = {"", "your_16_digit_app_password", "your-app-password"}
    if not sender_email or not sender_password or sender_password.lower() in placeholders:
        return (
            False,
            "SMTP credentials not configured. Please set SMTP_EMAIL and SMTP_PASSWORD in Streamlit secrets or .env file.",
        )

    dept_display = department if department else (specialization or "General")
    clean_target_email = to_email.strip()

    msg = EmailMessage()
    msg["Subject"] = "Your Doctor Login Credentials – Patient Care Management System"
    msg["From"] = f"SmartCare System <{sender_email}>"
    msg["To"] = clean_target_email
    msg["Reply-To"] = f"SmartCare System <{sender_email}>"

    plain_body = f"""Dear Dr. {doctor_name},

Your doctor account has been successfully created by the Administrator.

Your login credentials for the Patient Care Management System are:

--------------------------------------------------
Username: {username}
Password: {password}
Specialization: {specialization}
Department: {dept_display}
--------------------------------------------------

Please access the system portal to sign in with your credentials.

*** IMPORTANT: THIS IS AN AUTOMATED NO-REPLY EMAIL ***
Do not reply directly to this email address as incoming messages to this address are not monitored.
If you require assistance, please contact your System Administrator directly.

Regards,
SmartCare Administration
Patient Care Management System
"""
    msg.set_content(plain_body)

    html_body = f"""<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <style>
        body {{ font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif; line-height: 1.6; color: #1e293b; background-color: #f8fafc; margin: 0; padding: 20px; }}
        .card {{ max-width: 600px; margin: 0 auto; background: #ffffff; border-radius: 12px; border: 1px solid #e2e8f0; box-shadow: 0 4px 6px -1px rgba(0, 0, 0, 0.1); overflow: hidden; }}
        .header {{ background: #2563eb; color: #ffffff; padding: 24px; text-align: center; }}
        .header h1 {{ margin: 0; font-size: 22px; font-weight: 600; }}
        .content {{ padding: 32px; }}
        .cred-box {{ background: #f1f5f9; border-left: 4px solid #2563eb; padding: 20px; border-radius: 6px; margin: 24px 0; }}
        .field {{ margin-bottom: 12px; }}
        .label {{ font-weight: 600; color: #64748b; font-size: 13px; text-transform: uppercase; letter-spacing: 0.5px; }}
        .value {{ font-size: 16px; font-weight: 600; color: #0f172a; margin-top: 2px; }}
        .footer {{ background: #f8fafc; padding: 20px 32px; font-size: 13px; color: #64748b; border-top: 1px solid #e2e8f0; text-align: center; }}
        .badge {{ display: inline-block; background: #dbeafe; color: #1e40af; padding: 4px 10px; border-radius: 12px; font-size: 12px; font-weight: 600; }}
    </style>
</head>
<body>
    <div class="card">
        <div class="header">
            <h1>SmartCare Patient Care System</h1>
        </div>
        <div class="content">
            <h2>Welcome, Dr. {doctor_name}!</h2>
            <p>Your official doctor portal account has been created by the System Administrator. Below are your assigned account login credentials:</p>
            
            <div class="cred-box">
                <div class="field">
                    <div class="label">Username</div>
                    <div class="value"><code>{username}</code></div>
                </div>
                <div class="field">
                    <div class="label">Password</div>
                    <div class="value"><code>{password}</code></div>
                </div>
                <div class="field">
                    <div class="label">Specialization & Department</div>
                    <div class="value">{specialization} <span class="badge">{dept_display}</span></div>
                </div>
            </div>

            <p>Please log in to the portal and update your password after your first sign in for security reasons.</p>
        </div>
        <div class="footer">
            <p><strong>Note:</strong> This is an automated email notification. Please do not reply directly to this message.</p>
            <p>&copy; SmartCare Administration</p>
        </div>
    </div>
</body>
</html>
"""
    msg.add_alternative(html_body, subtype="html")

    try:
        if smtp_port == 465:
            with smtplib.SMTP_SSL(smtp_server, smtp_port, timeout=15) as server:
                server.login(sender_email, sender_password)
                server.send_message(msg)
        else:
            with smtplib.SMTP(smtp_server, smtp_port, timeout=15) as server:
                server.starttls()
                server.login(sender_email, sender_password)
                server.send_message(msg)
        return True, f"Email successfully delivered to {clean_target_email}."
    except Exception as exc:
        return False, f"Failed to send email: {exc}"

