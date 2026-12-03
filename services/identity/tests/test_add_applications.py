"""Owners add applications themselves: a free trial the first time, billed only after it."""

import re
from datetime import date

from sqlalchemy import select

from app import billing
from app.models import Membership, Organization, Subscription

from .conftest import csrf_of, enter_code, make_user, sign_in
from .test_billing import DUE, price


def signed_in_owner(client, db, apps=("pos",)) -> Organization:
    make_user(db, apps=apps)
    sign_in(client)
    enter_code(client)
    return db.scalar(select(Organization))


def test_the_owner_sees_what_to_add_and_starts_a_trial(client, db):
    org = signed_in_owner(client, db)
    page = client.get("/home?stay=1").text
    assert "Add an application" in page and "Nezal HR" in page and "Nezal Service Desk" in page
    assert "Nezal Assets" not in page  # not offered yet
    assert not re.search(r'action="/applications/pos/add"', page)  # already has it

    token = csrf_of(client, "/home?stay=1")
    res = client.post("/applications/servicedesk/add", data={"csrf": token}, follow_redirects=False)
    assert res.status_code in (302, 303) and res.headers["location"] == "/home?added=servicedesk"
    db.expire_all()
    sub = db.scalar(select(Subscription).where(Subscription.application_code == "servicedesk"))
    assert sub.status == "trial" and sub.free_until is not None and sub.ends_at is None
    assert org.can_use("servicedesk")
    assert "is ready for your business" in client.get("/home?added=servicedesk").text


def test_a_free_trial_is_not_billed_until_it_ends(client, db):
    org = signed_in_owner(client, db)
    org.billing_due_at = billing.end_of_day(DUE)
    db.commit()
    price(db, "pos", (1, 10, 10000))
    price(db, "hr", (1, 10, 20000))
    db.add(Subscription(organization_id=org.id, application_code="hr", status="trial",
                        free_until=billing.end_of_day(date(2030, 3, 25))))
    db.commit()
    db.refresh(org)
    assert [c.application_code for c in billing.charges_for(db, org)] == ["pos"]  # March 10: still free
    april = billing.end_of_day(date(2030, 4, 10))
    assert [c.application_code for c in billing.charges_for(db, org, april)] == ["hr", "pos"]


def test_an_application_used_before_comes_back_without_a_new_trial(client, db):
    org = signed_in_owner(client, db)
    db.add(Subscription(organization_id=org.id, application_code="hr", status="cancelled"))
    db.commit()
    page = client.get("/home?stay=1").text
    assert "Add again" in page
    token = csrf_of(client, "/home?stay=1")
    client.post("/applications/hr/add", data={"csrf": token}, follow_redirects=False)
    db.expire_all()
    sub = db.scalar(select(Subscription).where(Subscription.application_code == "hr"))
    assert sub.status == "active" and sub.free_until is None


def test_only_owners_add_applications(client, db):
    org = signed_in_owner(client, db)
    membership = db.scalar(select(Membership).where(Membership.organization_id == org.id))
    membership.role = "admin"
    db.commit()
    page = client.get("/home?stay=1").text
    assert "Add an application" not in page
    token = csrf_of(client, "/home?stay=1")
    res = client.post("/applications/hr/add", data={"csrf": token}, follow_redirects=False)
    assert res.status_code == 403
    db.expire_all()
    assert db.scalar(select(Subscription).where(Subscription.application_code == "hr")) is None
    assert client.post("/applications/hr/add", data={"csrf": "wrong"}, follow_redirects=False).status_code in (400, 403)


def test_download_on_the_public_page_opens_the_app_of_the_persons_business(client, db):
    """"Download" for an application: sign in first, then the business's own address with the install window."""
    res = client.get("/get-app/pos", follow_redirects=False)
    assert res.headers["location"] == "/login?next=/get-app/pos"
    org = signed_in_owner(client, db)
    res = client.get("/get-app/pos", follow_redirects=False)
    assert res.status_code == 303 and res.headers["location"].endswith("/?install=1")
    assert f"pos.{org.slug}." in res.headers["location"]
    # An application the business does not have: the account page, which offers to add it.
    assert client.get("/get-app/campus", follow_redirects=False).headers["location"] == "/home?stay=1"
    assert client.get("/get-app/nothing", follow_redirects=False).headers["location"] == "/welcome"


def test_one_nezal_app_installed_from_the_public_page(client, db):
    """The public page installs one Nezal app (before signing in): it opens the list of the person's applications,
    after signing in when needed."""
    page = client.get("/welcome").text
    assert 'rel="manifest" href="/landing.webmanifest"' in page and page.count("Download Nezal") >= 2
    m = client.get("/landing.webmanifest").json()
    assert m["start_url"] == "/start" and m["scope"] == "/" and m["display"] == "standalone"
    sw = client.get("/landing-sw.js")
    assert sw.headers["content-type"].startswith("text/javascript") and "/home?stay=1" in sw.text
    assert client.get("/start", follow_redirects=False).headers["location"] == "/home?stay=1"
    assert client.get("/home?stay=1", follow_redirects=False).headers["location"] == "/login?next=/home%3Fstay%3D1"
    signed_in_owner(client, db)
    assert "Nezal POS" in client.get("/home?stay=1").text
