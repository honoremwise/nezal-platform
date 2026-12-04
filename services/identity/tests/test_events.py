"""Events with the other Nezal applications: a leaver loses POS; access changes are announced."""

import uuid

from sqlalchemy import select

from app import events
from app.models import Membership, Organization, OutboxEvent

from .conftest import make_user


def left(org_id, email):
    return {"id": str(uuid.uuid4()), "kind": "hr.employee.left", "org_id": str(org_id),
            "data": {"email": email, "employee_id": str(uuid.uuid4()), "left_on": "2030-02-28"}}


def announced(db, org_id):
    return [e.payload for e in db.scalars(select(OutboxEvent).where(OutboxEvent.org_id == org_id,
                                                                   OutboxEvent.kind == "identity.access.changed"))]


def test_a_leaver_loses_the_pos_tills(client, db):  # client: the app has started (its applications exist)
    make_user(db, apps=("pos", "hr"))  # aline owns Umucyo Pharmacy
    org = db.scalar(select(Organization))
    cashier = make_user(db, email="cashier@umucyo.rw", orgs=())
    db.add(Membership(user_id=cashier.id, organization_id=org.id, role="member", applications="pos:manager,hr"))
    db.commit()

    event = left(org.id, "Cashier@Umucyo.rw")
    assert events.handle(event) is True and events.handle(event) is False
    db.expire_all()
    membership = db.scalar(select(Membership).where(Membership.user_id == cashier.id))
    assert membership.applications == "hr"
    assert announced(db, org.id) == [{"user_id": str(cashier.id), "applications": ["hr"], "email": "cashier@umucyo.rw",
                                      "name": "Aline Uwase", "role": "member", "managed": []}]  # make_user names everyone Aline

    # The owner is not changed by HR; unknown people are ignored.
    events.handle(left(org.id, "aline@umucyo.rw"))
    events.handle(left(org.id, "nobody@umucyo.rw"))
    db.expire_all()
    assert len(announced(db, org.id)) == 1
