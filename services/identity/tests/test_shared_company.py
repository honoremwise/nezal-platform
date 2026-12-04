"""The company profile is typed once (Team page, by an owner) and shared with every application; the subscriptions
Nezal bills go to Nezal's own books (its company on the platform)."""

from datetime import date

from sqlalchemy import select

from app import billing
from app.models import Invoice, Organization, OutboxEvent

from .conftest import admin_signed_in, csrf_of, enter_code, make_user, sign_in
from .test_billing import at, billed_company, price


def kinds(db, org_id, kind):
    return [e.payload for e in db.scalars(select(OutboxEvent).where(OutboxEvent.org_id == org_id, OutboxEvent.kind == kind))]


def test_owner_saves_the_company_once_for_every_application(client, db):
    make_user(db, apps=("pos", "finance"))
    sign_in(client)
    enter_code(client)
    org = db.scalar(select(Organization))
    form = csrf_of(client, "/team")
    bad = client.post("/team/company", data={"csrf": form, "name": "Umucyo Pharmacy", "email": "not-an-email"})
    assert bad.status_code == 422
    sent = client.post("/team/company", data={"csrf": form, "name": "Umucyo Pharmacy Ltd", "tin": "102345678",
                                              "address": "KG 11 Ave, Kigali", "phone": "+250 788 123 456",
                                              "email": "Info@Umucyo.rw", "payment_details": "BK 00040-123"},
                       follow_redirects=False)
    assert sent.status_code == 303 and "notice=company" in sent.headers["location"]
    db.expire_all()
    assert org.name == "Umucyo Pharmacy Ltd" and org.tin == "102345678" and org.email == "info@umucyo.rw"
    shared = kinds(db, org.id, "identity.company.changed")[-1]
    assert shared["tin"] == "102345678" and shared["payment_details"] == "BK 00040-123" and "finance" in shared["apps"]
    assert "Umucyo Pharmacy Ltd" in client.get("/team").text


def test_subscription_invoices_go_to_nezals_own_books(client, db):
    price(db, "pos", (1, None, 9999), model="per_business")
    org = billed_company(db)
    nezal = Organization(name="Nezal", slug="nezal", business_type="other", country="RW")
    db.add(nezal)
    db.commit()
    billing.run_billing(db, at(date(2030, 3, 5)))
    invoice = db.scalar(select(Invoice))
    issued = kinds(db, nezal.id, "identity.invoice.issued")
    assert len(issued) == 1 and issued[0]["client"] == org.name and issued[0]["total"] == 9999
    billing.mark_paid(db, invoice, None, "BK-77", date(2030, 3, 8))
    db.commit()
    assert kinds(db, nezal.id, "identity.invoice.paid")[0]["reference"] == "BK-77"
    assert kinds(db, org.id, "identity.invoice.issued") == []  # the client's own books are not told


def test_the_admin_dashboard_shows_what_companies_owe(client, db):
    price(db, "pos", (1, None, 9999), model="per_business")
    billed_company(db)
    billing.run_billing(db, at(date(2030, 3, 5)))
    admin_signed_in(client, db)
    page = client.get("/admin").text
    assert "9,999 RWF" in page and "unpaid in 1 subscription invoice" in page


def test_a_change_made_in_an_application_comes_back_and_goes_everywhere(client, db):
    import uuid

    from app import events

    make_user(db, apps=("pos", "finance"))  # aline@umucyo.rw, owner
    org = db.scalar(select(Organization))
    change = {"id": str(uuid.uuid4()), "kind": "finance.company.changed", "org_id": str(org.id),
              "data": {"by": "Aline@Umucyo.rw", "tin": "109999999", "payment_details": "MoMo Pay 555555"}}
    assert events.handle(change)
    db.expire_all()
    assert org.tin == "109999999" and org.payment_details == "MoMo Pay 555555"
    shared = kinds(db, org.id, "identity.company.changed")[-1]
    assert shared["tin"] == "109999999"  # on to HR, POS, Desk, Campus (and back to Finance, which already has it)
    stranger = {**change, "id": str(uuid.uuid4()), "data": {"by": "nobody@else.rw", "tin": "100000001"}}
    events.handle(stranger)
    db.expire_all()
    assert org.tin == "109999999"  # only the company's owners and administrators


def test_an_owner_puts_two_companies_in_a_group(client, db):
    make_user(db, orgs=("Umucyo Pharmacy", "Umucyo Holdings"), apps=("finance",))
    sign_in(client)
    enter_code(client)
    orgs = {o.name: o for o in db.scalars(select(Organization))}
    current, other = "Umucyo Pharmacy", orgs["Umucyo Holdings"]
    client.post("/choose-organization", data={"csrf": csrf_of(client, "/choose-organization"),
                                              "organization_id": str(orgs[current].id)})
    page = client.get("/team").text
    assert 'id="group"' in page and other.name in page
    form = csrf_of(client, "/team")
    bad = client.post("/team/group", data={"csrf": form, "parent": "00000000-0000-0000-0000-000000000000"})
    assert bad.status_code == 422
    done = client.post("/team/group", data={"csrf": form, "parent": str(other.id)}, follow_redirects=False)
    assert done.status_code == 303 and "notice=group" in done.headers["location"]
    db.expire_all()
    assert orgs[current].group_parent_id == other.id
    told = kinds(db, other.id, "identity.group.changed")[-1]
    assert [m["name"] for m in told["members"]] == [current]


def test_the_status_page_and_its_json(client, db):
    from app.config import get_settings
    from app.routes import status

    settings = get_settings()
    kept = settings.status_targets
    try:
        settings.status_targets = ""
        status._cache.update(at=0.0, rows=[])
        ok = client.get("/status.json")
        assert ok.status_code == 200 and ok.json()["services"][0]["up"] is True
        settings.status_targets = "Nezal Finance=http://127.0.0.1:9/api/health"
        status._cache.update(at=0.0, rows=[])
        down = client.get("/status.json")
        assert down.status_code == 503 and down.json()["services"][1] == {**down.json()["services"][1], "name": "Nezal Finance", "up": False}
        assert "Nezal Finance" in client.get("/status").text
    finally:
        settings.status_targets = kept
        status._cache.update(at=0.0, rows=[])
