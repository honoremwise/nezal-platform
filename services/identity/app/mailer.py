"""Outgoing email. Locally it goes to Mailpit; tests keep it in OUTBOX."""

import smtplib
from email.message import EmailMessage

from .config import get_settings

OUTBOX: list[EmailMessage] = []


def send(to: str, subject: str, body: str) -> None:
    settings = get_settings()
    msg = EmailMessage()
    msg["From"] = settings.mail_from
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(body)
    if settings.mail_backend == "memory":
        OUTBOX.append(msg)
        return
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as smtp:
        if settings.smtp_starttls:
            smtp.starttls()
        if settings.smtp_user:
            smtp.login(settings.smtp_user, settings.smtp_password)
        smtp.send_message(msg)
