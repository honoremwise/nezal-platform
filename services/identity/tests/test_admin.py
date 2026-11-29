from sqlalchemy import select

from app import billing, mailer
from app.models import AccessRequest, AuditLog, Invitation, Membership, Organization, PricePlan, Subscription, User

from .conftest import PASSWORD, admin_signed_in, csrf_of, enter_code, link_token, make_user, sign_in


def company_data(client, **overrides):
    data = {
        "name": "Kasha Rwanda",
        "slug": "kasha",
        "business_type": "pharmacy",
        "country": "RW",
        "tin": "100000001",  # made up
        "owner_name": "Aline Uwase",
        "owner_email": "aline@kasha.rw",
        "apps": ["pos"],
        "status": "trial",
        "ends_at": "2030-01-31",
        "csrf": csrf_of(client, "/admin/companies/new"),
    }
    data.update(overrides)
    return data


def create_company(client, **overrides):
    return client.post("/admin/companies", data=company_data(client, **overrides), follow_redirects=False)


def test_admin_area_is_hidden_from_everyone_else(client, db):
    assert client.get("/admin", follow_redirects=False).headers["location"].startswith("/login?next=")
    make_user(db)
    sign_in(client)
    enter_code(client)
    assert client.get("/admin").status_code == 404
    assert client.get("/admin/companies").status_code == 404


def test_super_admin_creates_a_company_and_the_owner_is_invited(client, db):
    admin_signed_in(client, db)
    response = create_company(client, apps=["pos", "hr"])
    assert response.status_code == 303
    org = db.scalar(select(Organization).where(Organization.slug == "kasha"))
    assert org.status == "active"
    subs = {s.application_code: s for s in org.subscriptions}
    assert set(subs) == {"pos", "hr"} and all(s.status == "trial" for s in subs.values())
    # The trial's end is the company's first payment date; billing decides access from there.
    assert all(s.ends_at is None for s in subs.values())
    assert billing.local_date(org.billing_due_at).isoformat() == "2030-01-31"
    assert db.scalar(select(Membership)) is None  # nobody joins until the invitation is accepted
    assert mailer.OUTBOX[-1]["To"] == "aline@kasha.rw"
    assert db.scalar(select(AuditLog).where(AuditLog.action == "company.create")).target == "kasha"


def test_the_owner_accepts_and_lands_on_their_applications(client, db):
    admin_signed_in(client, db)
    create_company(client)
    token = link_token("/invite")
    client.cookies.clear()

    page = client.get(f"/invite?token={token}")
    assert "Join Kasha Rwanda on Nezal" in page.text
    form = csrf_of(client, f"/invite?token={token}")
    short = client.post("/invite", data={"token": token, "full_name": "Aline", "password": "short", "confirm": "short", "csrf": form})
    assert short.status_code == 400
    done = client.post(
        "/invite",
        data={"token": token, "full_name": "Aline Uwase", "password": PASSWORD, "confirm": PASSWORD, "csrf": form},
        follow_redirects=False,
    )
    assert done.headers["location"] == "/home"
    home = client.get("/home?stay=1").text
    assert "pos.kasha.localhost" in home

    owner = db.scalar(select(User).where(User.email == "aline@kasha.rw"))
    assert owner.email_verified_at is not None and not owner.is_platform_admin
    assert db.scalar(select(Membership).where(Membership.user_id == owner.id)).role == "owner"
    assert client.get(f"/invite?token={token}").status_code == 400  # used once


def test_someone_who_already_has_an_account_joins_by_signing_in(client, db):
    make_user(db, email="aline@kasha.rw", orgs=("Old Shop",))
    admin_signed_in(client, db)
    create_company(client)
    token = link_token("/invite")
    client.cookies.clear()

    page = client.get(f"/invite?token={token}").text
    assert "Sign in as aline@kasha.rw" in page
    assert 'name="csrf"' not in page  # no accept button until they sign in
    # Posting anyway, while signed out, is refused.
    form = csrf_of(client, "/login")
    refused = client.post("/invite", data={"token": token, "csrf": form})
    assert refused.status_code == 403

    sign_in(client, email="aline@kasha.rw")
    enter_code(client)
    form = csrf_of(client, f"/invite?token={token}")
    joined = client.post("/invite", data={"token": token, "csrf": form}, follow_redirects=False)
    assert joined.headers["location"] == "/home"
    user = db.scalar(select(User).where(User.email == "aline@kasha.rw"))
    assert len(db.scalars(select(Membership).where(Membership.user_id == user.id)).all()) == 2


def test_a_new_invitation_replaces_the_old_one(client, db):
    admin_signed_in(client, db)
    create_company(client)
    first = link_token("/invite")
    org = db.scalar(select(Organization))
    form = csrf_of(client, f"/admin/companies/{org.id}")
    client.post(f"/admin/companies/{org.id}/invite", data={"email": "aline@kasha.rw", "full_name": "Aline", "role": "owner", "csrf": form})
    assert client.get(f"/invite?token={first}").status_code == 400
    assert len(db.scalars(select(Invitation)).all()) == 2


def test_short_name_rules_in_the_admin_form(client, db):
    admin_signed_in(client, db)
    assert create_company(client, slug="admin").status_code == 400
    assert create_company(client, slug="Bad Name").status_code == 400
    assert create_company(client).status_code == 303
    taken = create_company(client, owner_email="x@y.rw")
    assert taken.status_code == 400 and "already uses this short name" in taken.text


def test_setting_up_from_an_access_request(client, db):
    db.add(AccessRequest(full_name="Aline", email="aline@kasha.rw", business_name="Kasha Rwanda", business_type="pharmacy",
                         country="RW", tin="100000002", applications="pos,hr", locale="fr"))
    db.commit()
    admin_signed_in(client, db)
    access = db.scalar(select(AccessRequest))
    page = client.get(f"/admin/companies/new?request={access.id}").text
    assert 'value="kasha-rwanda"' in page and 'value="aline@kasha.rw"' in page and 'value="100000002"' in page
    assert create_company(client, slug="kasha-rwanda", apps=["pos", "hr"], request_id=str(access.id), locale="fr", tin="").status_code == 400
    create_company(client, slug="kasha-rwanda", apps=["pos", "hr"], request_id=str(access.id), locale="fr", tin="100000002")
    db.expire_all()
    assert db.get(AccessRequest, access.id).status == "set_up"
    assert db.scalar(select(Organization).where(Organization.slug == "kasha-rwanda")).tin == "100000002"
    assert "Vous êtes invité" in mailer.OUTBOX[-1]["Subject"]


def test_suspending_a_company_stops_its_applications(client, db):
    admin_signed_in(client, db)
    create_company(client)
    org = db.scalar(select(Organization))
    form = csrf_of(client, f"/admin/companies/{org.id}")
    client.post(f"/admin/companies/{org.id}/status", data={"status": "suspended", "csrf": form})
    db.expire_all()
    org = db.get(Organization, org.id)
    assert org.status == "suspended" and not org.can_use("pos") and org.current_applications() == []
    client.post(f"/admin/companies/{org.id}/status", data={"status": "active", "csrf": form})
    db.expire_all()
    assert db.get(Organization, org.id).can_use("pos")


def test_adding_changing_and_cancelling_applications(client, db):
    admin_signed_in(client, db)
    create_company(client)
    org = db.scalar(select(Organization))
    form = csrf_of(client, f"/admin/companies/{org.id}")
    client.post(f"/admin/companies/{org.id}/subscriptions", data={"application_code": "hr", "status": "active", "csrf": form})
    client.post(f"/admin/companies/{org.id}/subscriptions", data={"application_code": "pos", "status": "cancelled", "csrf": form})
    db.expire_all()
    org = db.get(Organization, org.id)
    assert org.current_applications() == ["hr"]
    assert len(db.scalars(select(Subscription)).all()) == 2


def plan_data(client, code="pos", **overrides):
    data = {"application_code": code, "name": "Standard", "model": "per_user_range", "currency": "RWF", "period": "month",
            "is_public": "on", "position": "0", "csrf": csrf_of(client, f"/admin/applications/{code}/plans/new")}
    data.update(overrides)
    return data


def test_prices_by_number_of_users_appear_on_the_public_page(client, db):
    admin_signed_in(client, db)
    # Price per user, cheaper as the business grows.
    tiers = {"min_0": "1", "max_0": "5", "amount_0": "10000", "min_1": "6", "max_1": "20", "amount_1": "8000",
             "min_2": "21", "max_2": "", "amount_2": "6000"}
    saved = client.post("/admin/plans", data=plan_data(client, **tiers), follow_redirects=False)
    assert saved.status_code == 303
    plan = db.scalar(select(PricePlan))
    assert [(t.min_users, t.max_users, t.amount) for t in plan.tiers] == [(1, 5, 10000), (6, 20, 8000), (21, None, 6000)]
    # Charged like tax brackets: each range's users at that range's price.
    assert plan.price_for(3) == 3 * 10000
    assert plan.price_for(12) == 5 * 10000 + 7 * 8000
    assert plan.price_for(30) == 5 * 10000 + 15 * 8000 + 10 * 6000
    page = client.get("/applications").text
    assert "10,000 RWF" in page and "21 users or more" in page and "per user" in page


def test_price_ranges_must_follow_each_other(client, db):
    admin_signed_in(client, db)
    gap = {"min_0": "1", "max_0": "5", "amount_0": "100", "min_1": "8", "max_1": "", "amount_1": "200"}
    response = client.post("/admin/plans", data=plan_data(client, **gap))
    assert response.status_code == 400 and "should start at 6 users" in response.text
    open_middle = {"min_0": "1", "max_0": "", "amount_0": "100", "min_1": "6", "max_1": "", "amount_1": "200"}
    assert client.post("/admin/plans", data=plan_data(client, **open_middle)).status_code == 400
    assert db.scalar(select(PricePlan)) is None


def test_one_price_per_business_and_hidden_plans(client, db):
    admin_signed_in(client, db)
    client.post("/admin/plans", data=plan_data(client, code="hr", model="per_business", amount_0="40000"))
    client.post("/admin/plans", data=plan_data(client, code="hr", name="Partner deal", model="per_business",
                                               amount_0="1000", is_public=""))
    page = client.get("/applications").text
    assert "40,000 RWF" in page and "Partner deal" not in page
    plan = db.scalar(select(PricePlan).where(PricePlan.name == "Standard"))
    assert plan.price_for(1) == plan.price_for(250) == 40000
    form = csrf_of(client, f"/admin/plans/{plan.id}")
    client.post(f"/admin/plans/{plan.id}/delete", data={"csrf": form})
    assert "40,000 RWF" not in client.get("/applications").text


def test_every_admin_change_is_in_the_audit_log(client, db):
    admin_signed_in(client, db)
    create_company(client)
    page = client.get("/admin/audit").text
    assert "company.create" in page and "boss@nezal.rw" in page


def test_people_get_a_nezal_page_and_programs_get_json_for_missing_pages(client, db):
    page = client.get("/admin", headers={"accept": "text/html"}, follow_redirects=False)
    assert page.status_code in (303, 307) or page.status_code == 404
    missing = client.get("/no-such-page", headers={"accept": "text/html"})
    assert missing.status_code == 404 and "Page not found" in missing.text
    assert client.get("/no-such-page", headers={"accept": "application/json"}).json() == {"detail": "Not Found"}


def test_dashboard_people_and_search(client, db):
    admin_signed_in(client, db)
    create_company(client)

    page = client.get("/admin")
    assert page.status_code == 200
    assert "Kasha Rwanda" in page.text  # newest company card
    assert "pos.kasha.localhost" in page.text
    assert "Company kasha was created" in page.text

    people = client.get("/admin/people")
    assert people.status_code == 200
    assert "boss@nezal.rw" in people.text

    found = client.get("/admin/search", params={"q": "kasha"})
    assert found.status_code == 200
    assert "Kasha Rwanda" in found.text
    assert client.get("/admin/search", params={"q": "zzz-nothing"}).status_code == 200


def test_super_admin_lands_in_the_console(client, db):
    admin_signed_in(client, db)
    assert client.get("/home", follow_redirects=False).headers["location"] == "/admin"
    assert client.get("/home?stay=1").status_code == 200  # "My Nezal account" still shows the account page
