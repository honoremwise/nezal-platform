import os
import time
import uuid
from pathlib import Path

from sqlalchemy.engine import make_url

# Tests run on PostgreSQL (row-level security is part of what they check), in their own
# database. The schema is rebuilt from the migrations, so refuse any name not ending in _test.
TEST_DATABASE_URL = os.environ.get(
    "HR_TEST_DATABASE_URL", "postgresql+psycopg://hr:hr@localhost:5432/hr_test"
)
if not (make_url(TEST_DATABASE_URL).database or "").endswith("_test"):
    raise RuntimeError("HR_TEST_DATABASE_URL must name a database ending in _test")
os.environ["HR_DATABASE_URL"] = TEST_DATABASE_URL
os.environ.setdefault("HR_SECRET_KEY", "test-secret-key-not-for-production-use")
os.environ.setdefault("HR_BASE_DOMAIN", "localhost")
os.environ.setdefault("HR_IDENTITY_PUBLIC_URL", "http://account.localhost")
# Nothing listens here: payroll falls back to its built-in rates unless a test supplies some.
os.environ.setdefault("HR_IDENTITY_INTERNAL_URL", "http://127.0.0.1:9")
os.environ["HR_MAIL_BACKEND"] = "memory"  # emails are kept in app.notify.OUTBOX

import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402

HERE = Path(__file__).resolve().parent.parent


def _create_test_database() -> None:
    target = make_url(TEST_DATABASE_URL)
    server = create_engine(target.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with server.connect() as conn:
        if not conn.scalar(text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": target.database}):
            conn.execute(text(f'CREATE DATABASE "{target.database}"'))
    server.dispose()


_create_test_database()
owner = create_engine(TEST_DATABASE_URL)  # the table owner: rebuilds and empties tables


@pytest.fixture(scope="session", autouse=True)
def schema():
    with owner.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
    config = Config(str(HERE / "alembic.ini"))
    config.set_main_option("script_location", str(HERE / "migrations"))
    command.upgrade(config, "head")
    yield


@pytest.fixture(autouse=True)
def empty_tables():
    from sqlalchemy.orm import close_all_sessions

    yield
    close_all_sessions()
    with owner.begin() as conn:
        conn.execute(text("TRUNCATE businesses CASCADE"))


from app import auth  # noqa: E402
from app.main import app  # noqa: E402
from app.routes.signin import remember_business  # noqa: E402

CSRF = "test-csrf"


class Business:
    def __init__(self, slug: str, name: str):
        self.id = uuid.uuid4()
        self.slug = slug
        self.name = name


@pytest.fixture
def kasha():
    return Business("kasha", "Kasha Rwanda")


@pytest.fixture
def simba():
    return Business("simba", "Simba Supermarket")


def person(business: Business, role: str = "owner", email: str = "aline@example.rw") -> auth.Person:
    return auth.Person(
        user_id=uuid.uuid4(), org_id=business.id, org_slug=business.slug, org_name=business.name, role=role,
        name="Aline Uwase", email=email, locale="en", expires=int(time.time()) + 900,
    )


def client_for(business: Business, role: str = "owner", email: str = "aline@example.rw") -> TestClient:
    """A browser already signed in to this business's HR address."""
    who = person(business, role, email)
    remember_business(who)
    client = TestClient(app, base_url=f"http://hr.{business.slug}.localhost")
    client.cookies.set(auth.SESSION_COOKIE, auth.pack_session(who))
    client.cookies.set(auth.CSRF_COOKIE, CSRF)
    client.headers["X-CSRF-Token"] = CSRF
    return client


def approve_payroll(business: Business, run_id: str):
    """A payroll is approved by people other than whoever made it: an HR manager, then the CEO (the default steps).
    New staff in tests get the starter joining checklist, never ticked: the approvers say why they go ahead."""
    reason = {"checklists_reason": "Checked with the team"}
    hr = client_for(business, role="admin", email="hr-approver@example.rw")
    first = hr.post(f"/api/payroll/runs/{run_id}/approve", json=reason)
    assert first.status_code == 200, first.text
    ceo = client_for(business, role="owner", email="ceo@example.rw")
    last = ceo.post(f"/api/payroll/runs/{run_id}/approve", json=reason)
    assert last.status_code == 200, last.text
    return last


@pytest.fixture(autouse=True)
def no_automatic_checklists(request, monkeypatch):
    """Tests written before checklists started by themselves count emails, notifications and tasks exactly: there the
    starter checklists stay off. Tests marked auto_checklists (and every real business) have them on."""
    if request.node.get_closest_marker("auto_checklists") is None:
        from app import checklists

        monkeypatch.setattr(checklists, "start", lambda *args, **kwargs: [])



def pytest_configure(config):
    config.addinivalue_line("markers", "auto_checklists: joining and leaving checklists start by themselves")
