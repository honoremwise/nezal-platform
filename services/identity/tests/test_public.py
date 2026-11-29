from sqlalchemy import select

from app import mailer
from app.models import AccessRequest, Application

from .conftest import csrf_of


def request_data(client, **overrides):
    data = {
        "full_name": "Aline Uwase",
        "email": "Aline@Kasha.rw",
        "phone": "+250780000000",
        "business_name": "Kasha Rwanda",
        "tin": "100 000 001",  # made up
        "business_type": "pharmacy",
        "country": "RW",
        "apps": ["pos", "hr"],
        "users": "12",
        "message": "We have 3 branches.",
        "csrf": csrf_of(client, "/request-access"),
    }
    data.update(overrides)
    return data


def test_self_sign_up_is_gone(client):
    assert client.get("/signup", follow_redirects=False).headers["location"] == "/request-access"
    assert "Request access" in client.get("/login").text


def test_request_access_is_stored_and_emailed_to_nezal_and_the_person(client, db):
    page = client.post("/request-access", data=request_data(client))
    assert page.status_code == 200 and "we received your request" in page.text
    saved = db.scalar(select(AccessRequest))
    assert (saved.email, saved.applications, saved.users, saved.status) == ("aline@kasha.rw", "pos,hr", 12, "new")
    assert saved.tin == "100000001"  # spaces dropped
    recipients = [m["To"] for m in mailer.OUTBOX]
    assert recipients == ["sales@nezal.localhost", "aline@kasha.rw"]
    assert "Kasha Rwanda" in mailer.OUTBOX[0].get_content() and "TIN: 100000001" in mailer.OUTBOX[0].get_content()


def test_a_rwandan_organisation_gives_its_nine_digit_tin(client, db):
    page = client.post("/request-access", data=request_data(client, tin=""))
    assert page.status_code == 400 and "Enter your organisation&#39;s TIN." in page.text
    for wrong in ("12345678", "1234567890", "10000000A"):
        page = client.post("/request-access", data=request_data(client, tin=wrong))
        assert page.status_code == 400 and "A TIN in Rwanda has 9 digits." in page.text
    assert db.scalar(select(AccessRequest)) is None


def test_request_access_checks_the_form(client, db):
    page = client.post("/request-access", data=request_data(client, email="nope", apps=[], users="many"))
    assert page.status_code == 400
    assert "Enter a valid email address." in page.text
    assert "Choose at least one application." in page.text
    assert "Enter a whole number." in page.text
    assert db.scalar(select(AccessRequest)) is None


def test_bots_and_floods_are_ignored(client, db):
    client.post("/request-access", data=request_data(client, website="http://spam"))
    assert db.scalar(select(AccessRequest)) is None and mailer.OUTBOX == []
    for _ in range(5):
        client.post("/request-access", data=request_data(client))
    assert len(db.scalars(select(AccessRequest)).all()) == 3


def test_public_page_lists_only_offered_applications(client, db):
    page = client.get("/applications").text
    assert "Nezal POS" in page and "Nezal HR" in page
    assert "Nezal Banking" not in page
    db.get(Application, "hr").available = False
    db.commit()
    page = client.get("/applications").text
    assert "Nezal HR" not in page
    assert 'value="hr"' not in client.get("/request-access").text
