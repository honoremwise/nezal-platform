"""Inbox items and emails from Nezal Projects: a task given to someone, comments and completions on tasks they
follow, mentions, project status updates, deadlines.

An email is queued with the change that causes it and sent only once that change is saved. Each one has a key;
the same key never goes out twice, so the background worker can check deadlines as often as it likes.
"""

import logging
import smtplib
import uuid
from email.message import EmailMessage
from email.utils import formataddr

from sqlalchemy import event, select
from sqlalchemy.orm import Session

from .config import get_settings
from .db import SessionLocal
from .models import Business, EmailLog, Notice

log = logging.getLogger("projects.email")
OUTBOX: list[EmailMessage] = []  # tests read what was "sent" here


def link(slug: str, path: str) -> str:
    s = get_settings()
    return f"{s.public_scheme}://{s.application_code}.{slug}.{s.base_domain}{path}"


def deliver(to: str, subject: str, body: str, reply_to: str | None = None, sender: str | None = None) -> None:
    s = get_settings()
    msg = EmailMessage()
    msg["From"] = formataddr((sender, s.mail_from.split("<")[-1].rstrip(">").strip())) if sender else s.mail_from
    msg["To"] = to
    msg["Subject"] = subject
    if reply_to:
        msg["Reply-To"] = reply_to
    msg.set_content(body)
    if s.mail_backend == "memory":
        OUTBOX.append(msg)
        return
    if s.mail_backend != "smtp":
        return
    with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=10) as smtp:
        if s.smtp_starttls:
            smtp.starttls()
        if s.smtp_user:
            smtp.login(s.smtp_user, s.smtp_password)
        smtp.send_message(msg)


def queue(db: Session, org_id: uuid.UUID, to: str | None, subject: str, body: str, kind: str,
          key: str | None = None) -> bool:
    """Send it once this session's changes are saved. False when there is nobody to write to, the company turned
    emails off, or this key was already sent."""
    if not to:
        return False
    business = db.get(Business, org_id)
    if business is None or not business.emails_enabled:
        return False
    key = (key or f"{kind}:{uuid.uuid4()}")[:160]
    pending = db.info.setdefault("mail", [])
    if any(p[0] == key for p in pending) or db.scalar(select(EmailLog.id).where(EmailLog.org_id == org_id, EmailLog.key == key)):
        return False
    db.add(EmailLog(org_id=org_id, key=key, kind=kind[:40], to=to[:254], subject=subject[:200]))
    signature = f"\n\n— {business.name} · Nezal Projects"
    pending.append((key, to, subject[:200], body + signature, None, f"{business.name} · Nezal Projects"))
    return True


@event.listens_for(SessionLocal, "after_commit")
def _send(session: Session) -> None:
    pending = session.info.pop("mail", [])
    for _key, to, subject, body, reply_to, sender in pending:
        try:
            deliver(to, subject, body, reply_to, sender)
        except (OSError, smtplib.SMTPException) as exc:  # never break the saved change because of email
            log.warning("email to %s not sent: %s", to, exc)


@event.listens_for(SessionLocal, "after_rollback")
def _drop(session: Session) -> None:
    session.info.pop("mail", None)


def tell(db: Session, org_id: uuid.UUID, to: str | None, subject: str, body: str, kind: str, key: str | None = None,
         task_id: uuid.UUID | None = None, project_id: uuid.UUID | None = None, by: str | None = None) -> bool:
    """An Inbox item for the person, and the email (when the company sends emails). True when the email was queued."""
    if not to:
        return False
    email = to.strip().lower()
    key = key or f"{kind}:{uuid.uuid4().hex}"
    notice_key = f"{key}:{email}"[:200]
    if not db.scalar(select(Notice.id).where(Notice.org_id == org_id, Notice.key == notice_key)):
        first = next((line.strip() for line in body.splitlines() if line.strip()), "")
        db.add(Notice(org_id=org_id, email=email, task_id=task_id, project_id=project_id, key=notice_key, kind=kind[:40],
                      title=subject[:300], body=first[:500], by_name=by))
    return queue(db, org_id, email, subject, body, kind, f"{key}:{email}")
