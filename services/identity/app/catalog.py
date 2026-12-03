"""The Nezal applications a business can subscribe to, and the web clients that sign in through us.

Kept in code and written to the database at start-up (see ensure_catalog), so a new application
is one line here.
"""

import re
import secrets
import unicodedata

from sqlalchemy import select
from sqlalchemy.orm import Session

# code, name, offered when first created, short description (super admins can change the last two)
APPLICATIONS = [
    ("pos", "Nezal POS", True, "Sell at the counter, manage stock, lots and expiry, for pharmacies, supermarkets and restaurants."),
    ("hr", "Nezal HR", True, "Employees, attendance with fingerprint devices, leave and payroll."),
    ("servicedesk", "Nezal Service Desk", True, "Requests from staff and customers: forms per request type, approvals, deadlines and a help centre."),
    ("campus", "Nezal Campus", True, "Universities: programmes and modules, admissions, students, registration, fees, marks and transcripts."),
    ("tasks", "Nezal Tasks", True, "Kanban boards with WIP limits, projects and OKRs, with flow analytics for every team."),
    ("projects", "Nezal Projects", True, "Tasks and projects the Asana way: My Tasks, Inbox, list, board, timeline and calendar, portfolios and goals."),
    ("finance", "Nezal Finance", True, "Accounting: invoices and bills, banking and reconciliation, VAT, budgets, profit and loss and balance sheet."),
    ("assets", "Nezal Assets", False, "Track equipment, who holds it, and its maintenance."),
    ("procurement", "Nezal Procurement", False, "Purchase requests, approvals, suppliers and orders."),
    ("banking", "Nezal Banking", False, "Core banking and microfinance."),
]

# Applications every member of a business that has them may open, for their own information
# (staff see only themselves there; managing them is still given person by person).
SELF_SERVICE = {"hr", "servicedesk", "tasks", "projects"}

# client id, application, where it may send people back to ({org} is the business short name)
CLIENTS = [
    ("pos-web", "pos", "{scheme}://pos.{org}.{domain}/auth/callback"),
    ("hr-web", "hr", "{scheme}://hr.{org}.{domain}/auth/callback"),
    ("servicedesk-web", "servicedesk", "{scheme}://servicedesk.{org}.{domain}/auth/callback"),
    ("campus-web", "campus", "{scheme}://campus.{org}.{domain}/auth/callback"),
    ("tasks-web", "tasks", "{scheme}://tasks.{org}.{domain}/auth/callback"),
    ("projects-web", "projects", "{scheme}://projects.{org}.{domain}/auth/callback"),
    ("finance-web", "finance", "{scheme}://finance.{org}.{domain}/auth/callback"),
]

RESERVED_SLUGS = {
    "www", "api", "app", "apps", "account", "accounts", "admin", "auth", "login", "mail", "mq",
    "static", "status", "help", "support", "billing", "docs", "nezal", "test", "dev", "staging",
} | {code for code, *_ in APPLICATIONS}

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

    for code, name, available, description in APPLICATIONS:
        app = db.get(Application, code)
        if app is None:
            db.add(Application(code=code, name=name, available=available, description=description))
        else:
            # Whether it is offered, and its description, are decided by super admins after creation.
            app.name = name
            if app.description is None:
                app.description = description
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
