import os
import time
import uuid
from pathlib import Path

from sqlalchemy.engine import make_url

# Tests run on PostgreSQL (row-level security is part of what they check), in their own
# database. The schema is rebuilt from the migrations, so refuse any name not ending in _test.
TEST_DATABASE_URL = os.environ.get(
    "CAMPUS_TEST_DATABASE_URL", "postgresql+psycopg://campus:campus@localhost:5432/campus_test"
)
if not (make_url(TEST_DATABASE_URL).database or "").endswith("_test"):
    raise RuntimeError("CAMPUS_TEST_DATABASE_URL must name a database ending in _test")
os.environ["CAMPUS_DATABASE_URL"] = TEST_DATABASE_URL
os.environ.setdefault("CAMPUS_SECRET_KEY", "test-secret-key-not-for-production-use")
os.environ.setdefault("CAMPUS_BASE_DOMAIN", "localhost")
os.environ.setdefault("CAMPUS_IDENTITY_PUBLIC_URL", "http://account.localhost")
os.environ["CAMPUS_MAIL_BACKEND"] = "memory"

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
def kut():
    return Business("kut", "Kigali University of Technology")


@pytest.fixture
def inema():
    return Business("inema", "Inema College")


def person(business: Business, role: str = "owner", email: str = "aline@example.rw", name: str = "Aline Uwase",
           **extra) -> auth.Person:
    return auth.Person(
        user_id=uuid.uuid5(uuid.NAMESPACE_URL, email), org_id=business.id, org_slug=business.slug, org_name=business.name,
        role=role, name=name, email=email, locale="en", expires=int(time.time()) + 900, **extra,
    )


def client_for(business: Business, role: str = "owner", email: str = "aline@example.rw", name: str = "Aline Uwase", app_role: str = "staff") -> TestClient:
    """A browser already signed in to this university's Campus address (owner: a Campus manager)."""
    who = person(business, role, email, name, app_role=app_role)
    remember_business(who)
    client = TestClient(app, base_url=f"http://campus.{business.slug}.localhost")
    client.cookies.set(auth.SESSION_COOKIE, auth.pack_session(who))
    client.cookies.set(auth.CSRF_COOKIE, CSRF)
    client.headers["X-CSRF-Token"] = CSRF
    return client


def public_client(business: Business) -> TestClient:
    """A visitor's browser on the university's Campus address, not signed in."""
    return TestClient(app, base_url=f"http://campus.{business.slug}.localhost")


@pytest.fixture
def outbox():
    from app import notify

    notify.OUTBOX.clear()
    yield notify.OUTBOX
    notify.OUTBOX.clear()


def kigali_today():
    """Today for the demo universities (Kigali): the tests' dates must match the app's, also near midnight UTC."""
    from datetime import datetime
    from zoneinfo import ZoneInfo

    return datetime.now(ZoneInfo("Africa/Kigali")).date()
