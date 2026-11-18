"""The Nezal applications a business can subscribe to, and the web clients that sign in through us.

Kept in code and written to the database at start-up (see ensure_catalog), so a new application
is one line here.
"""

import re
import secrets
import unicodedata

from sqlalchemy import select
from sqlalchemy.orm import Session

# code, name, open for new subscriptions
APPLICATIONS = [
    ("pos", "Nezal POS", True),
    ("hr", "Nezal HR", True),
    ("servicedesk", "Nezal Service Desk", False),
    ("assets", "Nezal Assets", False),
    ("procurement", "Nezal Procurement", False),
    ("banking", "Nezal Banking", False),
]

# client id, application, where it may send people back to ({org} is the business short name)
CLIENTS = [
    ("pos-web", "pos", "{scheme}://pos.{org}.{domain}/auth/callback"),
    ("hr-web", "hr", "{scheme}://hr.{org}.{domain}/auth/callback"),
]

RESERVED_SLUGS = {
    "www", "api", "app", "apps", "account", "accounts", "admin", "auth", "login", "mail", "mq",
    "static", "status", "help", "support", "billing", "docs", "nezal", "test", "dev", "staging",
} | {code for code, _, _ in APPLICATIONS}

SLUG_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{1,30})[a-z0-9]$")


def valid_slug(slug: str) -> bool:
    return bool(SLUG_RE.match(slug)) and "--" not in slug and slug not in RESERVED_SLUGS


def slugify(name: str) -> str:
    text = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    text = re.sub(r"[^a-z0-9]+", "-", text).strip("-")
    text = re.sub(r"-{2,}", "-", text)[:32].strip("-")
    if len(text) < 3 or text in RESERVED_SLUGS:
        text = f"business-{secrets.token_hex(3)}"
    return text


def ensure_catalog(db: Session) -> None:
    from .models import Application, OAuthClient

    for code, name, available in APPLICATIONS:
        app = db.get(Application, code)
        if app is None:
            db.add(Application(code=code, name=name, available=available))
        else:
            app.name, app.available = name, available
    db.flush()
    for client_id, app_code, template in CLIENTS:
        client = db.get(OAuthClient, client_id)
        if client is None:
            db.add(OAuthClient(client_id=client_id, application_code=app_code, redirect_uri_template=template))
        else:
            client.application_code, client.redirect_uri_template = app_code, template
    db.commit()


def available_applications(db: Session):
    from .models import Application

    return db.scalars(select(Application).where(Application.available.is_(True)).order_by(Application.code)).all()
