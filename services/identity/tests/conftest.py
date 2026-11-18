import os
import re

from sqlalchemy.engine import make_url

# Tests run on PostgreSQL, like production, in their own database. Every table is
# dropped after each test, so refuse any database whose name doesn't end in "_test".
TEST_DATABASE_URL = os.environ.get(
    "IDENTITY_TEST_DATABASE_URL", "postgresql+psycopg://identity:identity@localhost:5432/identity_test"
)
if not (make_url(TEST_DATABASE_URL).database or "").endswith("_test"):
    raise RuntimeError("IDENTITY_TEST_DATABASE_URL must name a database ending in _test")
os.environ["IDENTITY_DATABASE_URL"] = TEST_DATABASE_URL


def _create_test_database(url: str) -> None:
    """Create the test database on first use, through the server's default database."""
    from sqlalchemy import create_engine, text

    target = make_url(url)
    server = create_engine(target.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with server.connect() as conn:
        exists = conn.scalar(text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": target.database})
        if not exists:
            conn.execute(text(f'CREATE DATABASE "{target.database}"'))
    server.dispose()


_create_test_database(TEST_DATABASE_URL)
os.environ.setdefault("IDENTITY_MAIL_BACKEND", "memory")
os.environ.setdefault("IDENTITY_SECRET_KEY", "test-secret-key-not-for-production")
os.environ.setdefault("IDENTITY_SIGNING_KEY_PATH", os.path.join(__import__("tempfile").mkdtemp(), "signing-key.pem"))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy.orm import close_all_sessions  # noqa: E402

from app import mailer  # noqa: E402
from app.db import SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.catalog import slugify  # noqa: E402
from app.models import Base, Membership, Organization, Subscription, User  # noqa: E402
from app.security import hash_password  # noqa: E402

PASSWORD = "correct horse battery"


@pytest.fixture(autouse=True)
def fresh_db():
    Base.metadata.drop_all(engine)  # in case an earlier run stopped half way
    Base.metadata.create_all(engine)
    mailer.OUTBOX.clear()
    yield
    close_all_sessions()  # an open session would block dropping the tables
    Base.metadata.drop_all(engine)


@pytest.fixture
def db():
    session = SessionLocal()
    yield session
    session.close()


@pytest.fixture
def client():
    with TestClient(app, base_url="http://account.localhost") as c:
        yield c


def csrf_of(client: TestClient, path: str) -> str:
    page = client.get(path)
    match = re.search(r'name="csrf" value="([^"]+)"', page.text)
    assert match, f"no csrf field on {path}"
    return match.group(1)


def last_code() -> str:
    body = mailer.OUTBOX[-1].get_content()
    return re.search(r"\b(\d{6})\b", body).group(1)


def make_user(db, email="aline@umucyo.rw", orgs=("Umucyo Pharmacy",), verified=True, apps=("pos",)) -> User:
    from app.models import utcnow

    user = User(
        email=email,
        full_name="Aline Uwase",
        password_hash=hash_password(PASSWORD),
        email_verified_at=utcnow() if verified else None,
    )
    db.add(user)
    db.flush()
    for name in orgs:
        org = Organization(name=name, slug=slugify(name), business_type="pharmacy", country="RW")
        db.add(org)
        db.flush()
        db.add(Membership(user_id=user.id, organization_id=org.id, role="owner"))
        for code in apps:
            db.add(Subscription(organization_id=org.id, application_code=code, status="active"))
    db.commit()
    return user


def sign_in(client, email="aline@umucyo.rw", password=PASSWORD, **extra):
    token = csrf_of(client, "/login")
    return client.post(
        "/login", data={"email": email, "password": password, "csrf": token, **extra}, follow_redirects=False
    )


def enter_code(client, code=None, **extra):
    token = csrf_of(client, "/verify")
    return client.post("/verify", data={"code": code or last_code(), "csrf": token, **extra}, follow_redirects=False)


def make_admin(db, email="boss@nezal.rw") -> User:
    from app.models import utcnow

    user = User(
        email=email,
        full_name="Nezal Boss",
        password_hash=hash_password(PASSWORD),
        email_verified_at=utcnow(),
        is_platform_admin=True,
    )
    db.add(user)
    db.commit()
    return user


def admin_signed_in(client, db, email="boss@nezal.rw") -> User:
    user = make_admin(db, email)
    sign_in(client, email=email)
    enter_code(client)
    return user


def link_token(path: str) -> str:
    body = mailer.OUTBOX[-1].get_content()
    return re.search(path + r"\?token=([A-Za-z0-9_\-]+)", body).group(1)
