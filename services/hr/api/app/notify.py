"""Emails from Nezal HR: notices when something happens (leave asked or decided, training given...) and
reminders sent once a day (training due, reviews to finish, leave waiting for a decision...).

An email is queued with the change that causes it and sent only once that change is saved. Each one has a
key (e.g. "train-due-7:<enrollment>:<due date>"); the same key never goes out twice, so the daily job can
run as often as it likes. A company can turn emails off, and choose where HR's own notices go.
"""

import logging
import re
import smtplib
import uuid
from email.message import EmailMessage

from sqlalchemy import event, select
from sqlalchemy.orm import Session

from .config import get_settings
from .db import SessionLocal
from .models import Business, EmailLog, Employee, Notification

log = logging.getLogger("hr.email")
OUTBOX: list[EmailMessage] = []  # tests read what was "sent" here


def link(slug: str, path: str) -> str:
    s = get_settings()
    return f"{s.public_scheme}://hr.{slug}.{s.base_domain}{path}"


def deliver(to: str, subject: str, body: str, attachments: list[tuple[str, bytes, str]] | None = None) -> None:
    s = get_settings()
    msg = EmailMessage()
    msg["From"] = s.mail_from
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(body)
    for filename, data, mime in attachments or []:
        main, sub = mime.split("/", 1)
        msg.add_attachment(data, maintype=main, subtype=sub, filename=filename)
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


def queue(db: Session, org_id: uuid.UUID, to: str | None, subject: str, body: str, kind: str, key: str | None = None,
          attachments: list[tuple[str, bytes, str]] | None = None) -> bool:
    """Show it under the bell, and send it once this session's changes are saved. True when an email was queued;
    False when there is nobody to write to, the company turned emails off, or this key was already sent.
    to=HR (to_hr) reaches everyone who handles HR under the bell, and HR's address by email if there is one."""
    if not to:
        return False
    business = db.get(Business, org_id)
    if business is None:
        return False
    key = (key or f"{kind}:{uuid.uuid4()}")[:160]
    bell(db, org_id, ROLE_HR if to == ROLE_HR or (business.hr_email and to.lower() == business.hr_email.lower()) else to,
         subject, body, kind, key)
    if to in (ROLE_HR, ROLE_OWNER) or not business.emails_enabled:
        return False
    pending = db.info.setdefault("mail", [])
    if any(p[0] == key for p in pending):
        return False
    if db.scalar(select(EmailLog.id).where(EmailLog.org_id == org_id, EmailLog.key == key)):
        return False
    db.add(EmailLog(org_id=org_id, key=key, kind=kind[:40], to=to[:254], subject=subject[:200]))
    signature = f"\n\n— {business.name}, sent by Nezal HR\n{link(business.slug, '/')}"
    pending.append((key, to, subject[:200], body + signature, attachments))
    return True


ROLE_HR = "role:hr"
ROLE_OWNER = "role:owner"  # the business owner(s) / CEO, under the bell
LINK = re.compile(r"https?://hr\.[^/\s]+(/[^\s]*)")


def bell(db: Session, org_id: uuid.UUID, to: str, title: str, body: str, kind: str, key: str) -> None:
    """A notification under the bell (once per key)."""
    pending = db.info.setdefault("bell", set())
    if key in pending or db.scalar(select(Notification.id).where(Notification.org_id == org_id, Notification.key == key)):
        return
    pending.add(key)
    found = LINK.search(body)
    text = LINK.sub("", body).strip()
    db.add(Notification(org_id=org_id, key=key, recipient=to.lower()[:254], kind=kind[:40], title=title[:200],
                        body=(text[:497] + "...") if len(text) > 500 else text, link=(found.group(1) if found else "/")[:300]))


def to_hr(db: Session, org_id: uuid.UUID) -> str | None:
    """HR's email address, or (when the company has none) HR under the bell only."""
    business = db.get(Business, org_id)
    if business is None:
        return None
    return business.hr_email or ROLE_HR


def manager_or_hr(db: Session, employee: Employee) -> list[str]:
    """Who decides for this person: their line manager, their department's head, and HR's address."""
    found = []
    if employee.manager is not None and employee.manager.email and employee.manager.status == "active":
        found.append(employee.manager.email)
    from .models import Department
    dept = db.get(Department, employee.department_id) if employee.department_id else None
    head = db.get(Employee, dept.head_id) if dept is not None and dept.head_id else None
    if head is not None and head.id != employee.id and head.email and head.status == "active" \
            and head.email.lower() not in {f.lower() for f in found}:
        found.append(head.email)
    hr = to_hr(db, employee.org_id)
    if hr and hr.lower() not in {f.lower() for f in found}:
        found.append(hr)
    return found


@event.listens_for(SessionLocal, "after_commit")
def _send(session: Session) -> None:
    session.info.pop("bell", None)
    pending = session.info.pop("mail", [])
    for _key, to, subject, body, attachments in pending:
        try:
            deliver(to, subject, body, attachments)
        except (OSError, smtplib.SMTPException) as exc:  # never break the saved change because of email
            log.warning("email to %s not sent: %s", to, exc)


@event.listens_for(SessionLocal, "after_rollback")
def _drop(session: Session) -> None:
    session.info.pop("mail", None)
    session.info.pop("bell", None)
