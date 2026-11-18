from sqlalchemy import select

from app import mailer
from app.models import Membership, Organization, User

from .conftest import csrf_of, enter_code


def signup_data(client, **overrides):
    data = {
        "full_name": "Aline Uwase",
        "phone": "+250780000000",
        "business_name": "Umucyo Pharmacy Ltd",
        "business_type": "pharmacy",
        "country": "RW",
        "email": "Aline@Umucyo.rw",
        "password": "a long enough phrase",
        "terms": "on",
        "csrf": csrf_of(client, "/signup"),
    }
    data.update(overrides)
    return data


def test_signup_creates_owner_and_business_then_needs_the_emailed_code(client, db):
    response = client.post("/signup", data=signup_data(client), follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/verify"

    user = db.scalar(select(User).where(User.email == "aline@umucyo.rw"))
    assert user is not None and user.email_verified_at is None
    assert user.password_hash != "a long enough phrase"
    org = db.scalar(select(Organization))
    assert (org.name, org.business_type, org.country) == ("Umucyo Pharmacy Ltd", "pharmacy", "RW")
    membership = db.scalar(select(Membership))
    assert (membership.user_id, membership.organization_id, membership.role) == (user.id, org.id, "owner")
    assert mailer.OUTBOX[-1]["To"] == "aline@umucyo.rw"

    verified = enter_code(client)
    assert verified.status_code == 303 and verified.headers["location"] == "/home"
    db.expire_all()
    assert db.get(User, user.id).email_verified_at is not None
    home = client.get("/home")
    assert "Umucyo Pharmacy Ltd" in home.text


def test_signup_rejects_short_password_missing_terms_and_bad_email(client, db):
    response = client.post(
        "/signup",
        data=signup_data(client, password="short", terms="", email="not-an-email"),
        follow_redirects=False,
    )
    assert response.status_code == 400
    assert "Use at least 12 characters." in response.text
    assert "Please accept the terms" in response.text
    assert "Enter a valid email address." in response.text
    assert db.scalar(select(User)) is None
    assert mailer.OUTBOX == []


def test_signup_refuses_unknown_business_type_and_country(client, db):
    response = client.post(
        "/signup", data=signup_data(client, business_type="casino", country="XX"), follow_redirects=False
    )
    assert response.status_code == 400
    assert db.scalar(select(Organization)) is None


def test_signup_with_an_existing_email_is_refused(client, db):
    client.post("/signup", data=signup_data(client), follow_redirects=False)
    again = client.post("/signup", data=signup_data(client, business_name="Second"), follow_redirects=False)
    assert again.status_code == 400
    assert "already uses this email" in again.text
    assert len(db.scalars(select(Organization)).all()) == 1


def test_forms_without_the_csrf_value_are_refused(client, db):
    data = signup_data(client)
    data["csrf"] = "forged"
    assert client.post("/signup", data=data).status_code == 403
    assert db.scalar(select(User)) is None
