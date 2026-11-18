"""Owners and administrators manage their business's team; cashiers do not."""

from sqlalchemy import select

from app import mailer
from app.models import Invitation, Membership, User

from .conftest import PASSWORD, csrf_of, enter_code, link_token, make_user, sign_in


def signed_in_as(client, db, email, role="owner", org="Umucyo Pharmacy"):
    user = make_user(db, email=email, orgs=(org,))
    membership = db.scalar(select(Membership).where(Membership.user_id == user.id))
    membership.role = role
    db.commit()
    sign_in(client, email=email)
    enter_code(client)
    return membership


def test_owner_invites_a_cashier_who_joins(client, db):
    signed_in_as(client, db, "boss@umucyo.rw")
    assert "Team" in client.get("/home").text
    form = csrf_of(client, "/team")
    sent = client.post("/team/invite", data={"csrf": form, "full_name": "Eric Cashier", "email": "Eric@Umucyo.rw",
                                             "role": "member"}, follow_redirects=False)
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
    # A cashier does not see or open the team page.
    assert "/team" not in client.get("/home").text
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
