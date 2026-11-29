from sqlalchemy import select

from app import mailer
from app.config import get_settings
from app.models import Membership, Organization

from .conftest import PASSWORD, csrf_of, link_token, make_user

KEY = {"X-Nezal-Key": "k" * 32}


def test_students_get_their_own_account_not_billed(client, db, monkeypatch):
    monkeypatch.setattr(get_settings(), "internal_key", "k" * 32)
    make_user(db, email="owner@kut.rw", orgs=("Kigali Uni",), apps=("campus", "hr"))
    org = db.scalar(select(Organization).where(Organization.slug == "kigali-uni"))
    body = {"org": str(org.id), "email": "Belyse@Example.rw", "full_name": "Belyse Uwera"}
    assert client.post("/internal/students", json=body).status_code == 404  # no key, as if it did not exist
    first = client.post("/internal/students", json=body, headers=KEY).json()
    assert first == {"status": "invited", "user_id": None}
    assert mailer.OUTBOX[-1]["To"] == "belyse@example.rw"
    token = link_token("/invite")
    page = client.post("/invite", data={"token": token, "full_name": "Belyse Uwera", "password": PASSWORD, "confirm": PASSWORD,
                                        "csrf": csrf_of(client, f"/invite?token={token}")}, follow_redirects=False)
    assert page.status_code in (302, 303), page.text
    member = db.scalar(select(Membership).join(Membership.user).where(Membership.organization_id == org.id,
                                                                     Membership.role == "student"))
    assert member is not None and member.user.email == "belyse@example.rw"
    assert member.allows("campus") and not member.allows("hr") and member.app_role("campus") == "student"
    db.refresh(org)
    assert [m.role for m in org.staff] == ["owner"]  # the student is not counted for the bill
    again = client.post("/internal/students", json=body, headers=KEY).json()
    assert again["status"] == "active"
    gone = client.post("/internal/students/remove", json={"org": str(org.id), "email": "belyse@example.rw"}, headers=KEY).json()
    assert gone == {"removed": True}
    assert db.scalar(select(Membership).where(Membership.organization_id == org.id, Membership.role == "student")) is None


def test_someone_with_an_account_just_gets_access(client, db, monkeypatch):
    monkeypatch.setattr(get_settings(), "internal_key", "k" * 32)
    make_user(db, email="owner@kut.rw", orgs=("Kigali Uni",), apps=("campus",))
    make_user(db, email="eric@shop.rw", orgs=("Eric Shop",), apps=("pos",))
    org = db.scalar(select(Organization).where(Organization.slug == "kigali-uni"))
    r = client.post("/internal/students", json={"org": str(org.id), "email": "eric@shop.rw", "full_name": "Eric"}, headers=KEY).json()
    assert r["status"] == "active" and r["user_id"]
    assert "student portal" in mailer.OUTBOX[-1]["Subject"]
    staff = client.post("/internal/students", json={"org": str(org.id), "email": "owner@kut.rw", "full_name": "Owner"}, headers=KEY)
    assert staff.json()["status"] == "staff"
    bad = client.post("/internal/students", json={"org": str(org.id), "email": "not-an-email", "full_name": "X"}, headers=KEY)
    assert bad.status_code == 422
