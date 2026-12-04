"""The "Nezal POS" line at the bottom of documents: always shown on a trial; a paying company may hide it."""

from fastapi.testclient import TestClient

from app import auth
from app.main import app
from app.routes.signin import remember_business

from .conftest import CSRF, client_for, person

LINE = "Nezal POS: sell, track stock and stay compliant, even offline."


def signed_in(business, role="owner", paid=False) -> TestClient:
    who = person(business, role, paid=paid)
    remember_business(who)
    client = TestClient(app, base_url=f"http://pos.{business.slug}.localhost")
    client.cookies.set(auth.SESSION_COOKIE, auth.pack_session(who))
    client.cookies.set(auth.CSRF_COOKIE, CSRF)
    client.headers["X-CSRF-Token"] = CSRF
    return client


def last_line(client) -> str:
    import csv
    import io

    rows = list(csv.reader(io.StringIO(client.get("/api/reports/daily?format=csv").text.lstrip("\ufeff"))))
    return rows[-1][0]


def test_a_company_on_a_trial_always_shows_the_line(kasha):
    c = client_for(kasha)
    b = c.get("/api/business").json()
    assert (b["plan_paid"], b["show_tagline"]) == (False, True)
    assert c.put("/api/business/tagline", json={"hidden": True}).json()["detail"]["code"] == "tagline_needs_paid_plan"
    assert last_line(c) == LINE


def test_a_paying_company_may_hide_it_until_it_stops_paying(kasha):
    owner = signed_in(kasha, paid=True)
    assert signed_in(kasha, role="member", paid=True).put("/api/business/tagline", json={"hidden": True}).status_code == 403
    hidden = owner.put("/api/business/tagline", json={"hidden": True}).json()
    assert (hidden["plan_paid"], hidden["hide_tagline"], hidden["show_tagline"]) == (True, True, False)
    assert LINE not in owner.get("/api/reports/daily?format=csv").text
    # Payment late (or back on a trial): the next sign-in brings the line back, the choice is kept for later.
    late = signed_in(kasha, paid=False)
    b = late.get("/api/business").json()
    assert (b["plan_paid"], b["hide_tagline"], b["show_tagline"]) == (False, True, True)
    assert last_line(late) == LINE
    back = signed_in(kasha, paid=True).get("/api/business").json()
    assert back["show_tagline"] is False
