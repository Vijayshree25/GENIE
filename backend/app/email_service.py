"""SMTP delivery for email verification OTPs.

The plaintext OTP is only placed in the outgoing email message; it is never
logged or persisted. Only its HMAC hash is stored on the User row.
"""
from __future__ import annotations

import smtplib
import ssl
from email.message import EmailMessage

from .config import settings


class EmailDeliveryError(RuntimeError):
    """Raised when SMTP delivery is not configured or fails."""


def send_otp_email(to_email: str, otp: str, name: str = "") -> None:
    """Send the 6-digit verification code to ``to_email`` via SMTP."""
    host = settings.smtp_host
    from_email = settings.smtp_from_email
    if not host or not from_email:
        raise EmailDeliveryError("SMTP email delivery is not configured.")

    message = EmailMessage()
    message["Subject"] = "Your Twiggy Genie verification code"
    message["From"] = f"{settings.smtp_from_name} <{from_email}>"
    message["To"] = to_email
    greeting = f"Hi {name}," if name else "Hi,"
    message.set_content(
        f"{greeting}\n\n"
        f"Your Twiggy Genie verification code is {otp}.\n\n"
        f"This code expires in {settings.otp_expiry_minutes} minutes. "
        "If you did not create this account, you can ignore this email.\n\n"
        "— Twiggy Genie"
    )

    try:
        with smtplib.SMTP(host, settings.smtp_port, timeout=15) as smtp:
            if settings.smtp_use_tls:
                smtp.starttls(context=ssl.create_default_context())
            if settings.smtp_username:
                smtp.login(settings.smtp_username, settings.smtp_password or "")
            smtp.send_message(message)
    except Exception as exc:  # noqa: BLE001 - surface a generic delivery failure
        raise EmailDeliveryError("Could not send the verification email.") from exc
