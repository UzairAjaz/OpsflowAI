from __future__ import annotations

import smtplib
from email.message import EmailMessage

from app.config import settings


def _smtp_config() -> dict:
    if settings.smtp_email and settings.smtp_app_password:
        return {
            "host": "smtp.gmail.com",
            "port": 587,
            "use_ssl": False,
            "user": settings.smtp_email,
            "password": settings.smtp_app_password,
            "from": settings.smtp_email,
        }
    return {
        "host": settings.smtp_host,
        "port": settings.smtp_port,
        "use_ssl": settings.smtp_use_ssl,
        "user": settings.smtp_user,
        "password": settings.smtp_password,
        "from": settings.smtp_from,
    }


def email_configured() -> bool:
    config = _smtp_config()
    return bool(config["host"] and config["from"])


def send_email(*, to: str, subject: str, text: str) -> tuple[bool, str]:
    """Send a plain-text transactional email.

    Returns ``(ok, detail)`` and never includes credentials in the detail.
    """
    config = _smtp_config()
    if not config["host"] or not config["from"]:
        return False, "SMTP is not configured"

    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = config["from"]
    message["To"] = to
    message.set_content(text)

    try:
        if config["use_ssl"]:
            client = smtplib.SMTP_SSL(
                config["host"],
                config["port"],
                timeout=settings.notification_timeout_seconds,
            )
        else:
            client = smtplib.SMTP(
                config["host"],
                config["port"],
                timeout=settings.notification_timeout_seconds,
            )
        with client as smtp:
            if not config["use_ssl"] and config["user"]:
                smtp.starttls()
            if config["user"]:
                smtp.login(config["user"], config["password"])
            smtp.send_message(message)
        return True, "sent"
    except Exception as exc:
        return False, str(exc)[:300]


__all__ = ["email_configured", "send_email"]
