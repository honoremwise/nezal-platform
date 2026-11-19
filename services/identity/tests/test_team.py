"""Owners and administrators manage their business's team; cashiers do not."""

from sqlalchemy import select

from app import mailer
from app.models import Invitation, Membership, User

from .conftest import PASSWORD, csrf_of, enter_code, link_token, make_user, sign_in


def signed_in_as(client, db, email, role="owner", org="Umucyo Pharmacy", apps=("pos",)):
    user = make_user(db, email=email, orgs=(org,), apps=apps)
    membership = db.scalar(select(Membership).where(Membership.user_id == user.id))
    membership.role = role
    db.commit()
    sign_in(client, email=email)
    enter_code(client)
    return membership


def test_owner_invites_a_cashier_who_joins(client, db):
    signed_in_as(client, db, "boss@umucyo.rw")
    assert "Team" in client.get("/home?stay=1").text
    form = csrf_of(client, "/team")
    sent = client.post("/team/invite", data={"csrf": form, "full_name": "Eric Cashier", "email": "Eric@Umucyo.rw",
                                             "role": "member", "applications": ["pos"]}, follow_redirects=False)
    assert sent.status_code == 303
    invitation = db.scalar(select(Invitation).where(Invitation.email == "eric@umucyo.rw"))
    assert invitation.role == "member" and mailer.OUTBOX[-1]["To"] == "eric@umucyo.rw"
    assert "Eric Cashier" in client.get("/team").text

    token = link_token("/invite")
    client.cookies.clear()
    form = csrf_of(client, f"/invite?token={token}")
    client.post("/invite", data={"token": token, "full_name": "Eric Cashier", "password": PASSWORD,
                                 "confirm": PASSWORD, "csrf": form})
    eric = db.scalar(select(User).where(User.email == "eric@umucyo.rw"))
    assert db.scalar(select(Membership).where(Membership.user_id == eric.id)).role == "member"
    # A cashier with one application goes straight into it; ?stay=1 shows the account page.
    assert "pos.umucyo-pharmacy." in client.get("/home", follow_redirects=False).headers["location"]
    # A cashier does not see or open the team page.
    assert "/team" not in client.get("/home?stay=1").text
    assert client.get("/team").status_code == 404


def test_rules_for_administrators_and_owners(client, db):
    me = signed_in_as(client, db, "admin@umucyo.rw", role="admin")
    form = csrf_of(client, "/team")
    refused = client.post("/team/invite", data={"csrf": form, "full_name": "X", "email": "x@umucyo.rw", "role": "admin"})
    assert refused.status_code == 403 and "Only an owner" in refused.text
    # Another member of the same business (an owner) cannot be removed by an administrator.
    owner = make_user(db, email="owner2@umucyo.rw", orgs=())
    db.add(Membership(user_id=owner.id, organization_id=me.organization_id, role="owner"))
    db.commit()
    target = db.scalar(select(Membership).where(Membership.user_id == owner.id))
    assert client.post(f"/team/{target.id}/remove", data={"csrf": form}).status_code == 403
    assert client.post(f"/team/{me.id}/remove", data={"csrf": form}).status_code == 409  # not yourself


def test_owner_changes_roles_but_keeps_one_owner(client, db):
    me = signed_in_as(client, db, "solo@umucyo.rw")
    form = csrf_of(client, "/team")
    staff = make_user(db, email="staff@umucyo.rw", orgs=())
    db.add(Membership(user_id=staff.id, organization_id=me.organization_id, role="member"))
    db.commit()
    target = db.scalar(select(Membership).where(Membership.user_id == staff.id))
    assert client.post(f"/team/{target.id}/role", data={"csrf": form, "role": "admin"},
                       follow_redirects=False).status_code == 303
    db.expire_all()
    assert target.role == "admin"
    assert client.post(f"/team/{target.id}/remove", data={"csrf": form}, follow_redirects=False).status_code == 303
    assert db.scalar(select(Membership).where(Membership.user_id == staff.id)) is None


def test_people_see_and_open_only_the_applications_they_were_given(client, db):
    from urllib.parse import urlencode

    me = signed_in_as(client, db, "owner@umucyo.rw", apps=("pos", "hr"))
    form = csrf_of(client, "/team")
    none = client.post("/team/invite", data={"csrf": form, "full_name": "Eric", "email": "eric@umucyo.rw", "role": "member"})
    assert none.status_code == 400 and "at least one application" in none.text
    client.post("/team/invite", data={"csrf": form, "full_name": "Eric", "email": "eric@umucyo.rw", "role": "member",
                                      "applications": ["pos", "banking"]})  # not a business application: ignored
    assert db.scalar(select(Invitation).where(Invitation.email == "eric@umucyo.rw")).applications == "pos"

    staff = make_user(db, email="clerk@umucyo.rw", orgs=())
    db.add(Membership(user_id=staff.id, organization_id=me.organization_id, role="member", applications="hr"))
    db.commit()
    target = db.scalar(select(Membership).where(Membership.user_id == staff.id))
    saved = client.post(f"/team/{target.id}/applications", data={"csrf": form, "applications": ["pos", "hr"]},
                        follow_redirects=False)
    assert saved.status_code == 303
    db.expire_all()
    assert target.applications == "hr,pos"
    client.post(f"/team/{target.id}/applications", data={"csrf": form, "applications": ["pos"]})
    db.expire_all()
    assert target.applications == "pos"

    # The cashier signs in: POS, and HR for their own information (every member of a business with HR).
    client.cookies.clear()
    sign_in(client, email="clerk@umucyo.rw")
    enter_code(client)
    page = client.get("/home?stay=1").text
    assert "Nezal POS" in page and "Nezal HR" in page
    assert target.allows("hr") and target.app_role("hr") == "staff" and not target.allows("banking")
    params = {"client_id": "hr-web", "redirect_uri": "http://hr.umucyo-pharmacy.localhost/auth/callback",
              "response_type": "code", "scope": "openid", "state": "s", "code_challenge": "x" * 43,
              "code_challenge_method": "S256"}
    assert client.get("/authorize?" + urlencode(params), follow_redirects=False).status_code in (302, 303)
    pos = {**params, "client_id": "pos-web", "redirect_uri": "http://pos.umucyo-pharmacy.localhost/auth/callback"}
    assert client.get("/authorize?" + urlencode(pos), follow_redirects=False).status_code in (302, 303)


def test_signing_out_from_an_application(client, db):
    signed_in_as(client, db, "solo2@umucyo.rw")
    page = client.get("/signout")
    assert page.status_code == 200 and 'action="/logout"' in page.text
    form = csrf_of(client, "/signout")
    out = client.post("/logout", data={"csrf": form}, follow_redirects=False)
    assert out.headers["location"].startswith("/login")
    assert client.get("/home", follow_redirects=False).headers["location"].startswith("/login")
    assert client.get("/signout", follow_redirects=False).headers["location"].startswith("/login")


def test_staff_can_manage_one_application(client, db):
    from app import tokens

    me = signed_in_as(client, db, "owner3@umucyo.rw", apps=("pos", "hr"))
    form = csrf_of(client, "/team")
    staff = make_user(db, email="hr@umucyo.rw", orgs=())
    db.add(Membership(user_id=staff.id, organization_id=me.organization_id, role="member", applications="pos"))
    db.commit()
    target = db.scalar(select(Membership).where(Membership.user_id == staff.id))
    client.post(f"/team/{target.id}/applications", data={"csrf": form, "applications": ["hr"], "managed": ["hr", "pos"]})
    db.expire_all()
    assert target.applications == "hr:manager"  # pos was not given, so it cannot be managed
    assert target.allows("hr") and not target.allows("pos")
    assert (target.app_role("hr"), target.app_role("pos")) == ("manager", "staff")
    token, _ = tokens.access_token(user=staff, organization=target.organization, role="member", application_code="hr",
                                   client_id="hr-web", app_role=target.app_role("hr"))
    assert tokens.read_access_token(token)["app_role"] == "manager"
    assert "Nezal HR (manager)" in client.get("/team").text or "manager" in client.get("/team").text


def test_signing_in_goes_straight_into_an_application(client, db):
    from app.routes.oidc import LAST_APP_COOKIE

    signed_in_as(client, db, "owner9@umucyo.rw", apps=("pos", "hr"))
    # Not the self-service one everybody has: the business application.
    assert "pos.umucyo-pharmacy." in client.get("/home", follow_redirects=False).headers["location"]
    client.cookies.set(LAST_APP_COOKIE, "hr", domain="account.localhost")
    assert "hr.umucyo-pharmacy." in client.get("/home", follow_redirects=False).headers["location"]
    assert client.get("/home?stay=1").status_code == 200  # "My Nezal account" still shows the account page
