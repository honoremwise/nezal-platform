"""A company group: the parent's reports add up its companies (each in the parent's currency); owners only."""

import uuid
from datetime import date, timedelta

from app import events

from .conftest import client_for
from .test_finance import acc

D = (date.today() - timedelta(days=3)).isoformat()


def sale(c, amount):
    made = c.post("/api/journals", json={"date": D, "memo": "Cash sales", "lines": [
        {"account_id": acc(c, "1050")["id"], "debit": amount}, {"account_id": acc(c, "4000")["id"], "credit": amount}]})
    assert made.status_code == 201, made.text


def test_group_profit_and_loss_and_balance_sheet(kasha, simba):
    parent, child = client_for(kasha), client_for(simba)
    assert parent.get("/api/reports/group").json()["detail"]["code"] == "no_group"
    events.handle({"id": str(uuid.uuid4()), "kind": "identity.group.changed", "org_id": str(kasha.id),
                   "data": {"parent_slug": kasha.slug, "members": [{"org_id": str(simba.id), "slug": simba.slug, "name": "Simba Stores"}]}})
    assert [m["name"] for m in parent.get("/api/reports/group/members").json()] == ["Simba Stores"]
    sale(parent, 300_000)
    sale(child, 100_000)
    pnl = parent.get("/api/reports/group").json()
    assert [x["included"] for x in pnl["companies"]] == [True, True]
    sales = next(r for r in pnl["rows"] if r["code"] == "4000")
    assert sales["values"] == [300_000, 100_000] and sales["total"] == 400_000
    assert pnl["net_profit"]["total"] == 400_000
    bs = parent.get("/api/reports/group", params={"report": "balance-sheet"}).json()
    assert bs["balanced"] and bs["totals"]["asset"]["total"] == 400_000
    clerk = client_for(kasha, role="member", email="clerk@kasha.rw", name="Claire Clerk", app_role="manager")
    assert clerk.get("/api/reports/group").json()["detail"]["code"] == "owners_only"
