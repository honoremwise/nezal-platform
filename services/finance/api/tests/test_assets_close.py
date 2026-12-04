"""Fixed assets depreciated month by month (straight line and declining), never twice; sold with a gain; owned before
Nezal (opening); accruals that reverse by themselves; closing and reopening a month. Every number is checked."""

from datetime import date, timedelta

from .conftest import client_for
from .test_finance import acc, customer

TODAY = date.today()


def month(back: int, day: int = 1) -> date:
    k = TODAY.year * 12 + TODAY.month - 1 - back
    return date(k // 12, k % 12 + 1, day)


def end_of(back: int) -> date:
    return month(back - 1) - timedelta(days=1)


def bal(c, code):
    return acc(c, code)["balance"]


def test_a_vehicle_depreciated_then_sold(kasha):
    c = client_for(kasha)
    garage = customer(c, "Toyota Rwanda", kind="vendor")
    vehicles = acc(c, "1510")
    bill = c.post("/api/bills", params={"approve": True}, json={"contact_id": garage["id"], "date": month(3, 10).isoformat(),
                  "lines": [{"description": "Hilux pickup", "unit_price": 12_000_000, "account_id": vehicles["id"]}]}).json()
    assert bill["status"] == "open" and bal(c, "1510") == 12_000_000
    assert c.post("/api/assets", json={"name": "X", "asset_account_id": acc(c, "6100")["id"], "bought_on": month(3).isoformat(), "cost": 1,
                                       "life_months": 1}).json()["detail"]["code"] == "invalid_account"
    car = c.post("/api/assets", json={"name": "Hilux pickup", "tag": "RAD 123 A", "asset_account_id": vehicles["id"],
                                      "bought_on": month(3, 10).isoformat(), "cost": 12_000_000, "life_months": 48}).json()
    assert car["starts_on"] == month(3).isoformat() and len(car["schedule"]) == 48 and car["schedule"][-1]["value"] == 0
    assert car["schedule"][0]["depreciation"] == 250_000

    run = c.post("/api/assets/depreciate", json={"until": end_of(1).isoformat()}).json()
    assert (run["total"], run["assets"]) == (750_000, 1)  # three months
    assert c.post("/api/assets/depreciate", json={"until": end_of(1).isoformat()}).json()["total"] == 0  # never twice
    assert bal(c, "7000") == 750_000 and bal(c, "1590") == -750_000

    bank = acc(c, "1000")
    sold = c.post(f"/api/assets/{car['id']}/dispose", json={"date": TODAY.isoformat(), "amount": 11_500_000, "account_id": bank["id"],
                                                            "reason": "Sold to Kigali Movers"}).json()
    assert sold["status"] == "disposed" and sold["book_value"] == 11_250_000
    assert bal(c, "1510") == 0 and bal(c, "1590") == 0
    gain = next(a for a in c.get("/api/accounts").json() if a["key"] == "disposal")
    assert gain["balance"] == 250_000
    tb = c.get("/api/reports/trial-balance").json()
    assert tb["debit"] == tb["credit"]


def test_declining_and_opening_assets(kasha):
    c = client_for(kasha)
    equipment = acc(c, "1500")
    laptop = c.post("/api/assets", json={"name": "Laptops", "asset_account_id": equipment["id"], "bought_on": month(2).isoformat(),
                                         "cost": 3_000_000, "life_months": 36, "method": "declining", "rate": 40}).json()
    assert [x["depreciation"] for x in laptop["schedule"][:2]] == [100_000, 96_667]
    old = c.post("/api/assets", json={"name": "Generator", "asset_account_id": equipment["id"], "bought_on": month(10).isoformat(),
                                      "cost": 6_000_000, "life_months": 60, "opening": True, "depreciated_before": 900_000,
                                      "booked_until": end_of(2).isoformat()}).json()
    assert old["depreciated"] == 900_000 and old["book_value"] == 5_100_000
    assert bal(c, "1500") == 6_000_000 and bal(c, "1590") == -900_000
    run = c.post("/api/assets/depreciate", json={"until": end_of(1).isoformat()}).json()
    # Laptops: two months (100,000 + 96,667); generator: one month (100,000).
    assert run["total"] == 296_667 and run["assets"] == 2
    listing = c.get("/api/assets").json()
    assert listing["depreciated"] == 900_000 + 296_667 and listing["book_value"] == 9_000_000 - 1_196_667


def test_accrual_and_closing_the_month(kasha):
    owner = client_for(kasha)
    clerk = client_for(kasha, role="member", email="clerk@kasha.rw", name="Claire Clerk", app_role="manager")
    rent, other = acc(owner, "6100"), acc(owner, "2300")
    accrued = owner.post("/api/journals", json={"date": end_of(1).isoformat(), "memo": "Rent for last month, not billed yet",
                                                "reverse_on": month(0).isoformat(),
                                                "lines": [{"account_id": rent["id"], "debit": 300_000}, {"account_id": other["id"], "credit": 300_000}]})
    assert accrued.status_code == 201 and accrued.json()["reversed"]
    pnl = owner.get("/api/reports/profit-and-loss", params={"since": month(1).isoformat(), "until": end_of(1).isoformat()}).json()
    assert pnl["totals"]["expenses"] == 300_000
    assert bal(owner, "6100") == 0  # reversed on the first of this month

    check = owner.get("/api/close", params={"month": month(1).strftime("%Y-%m")}).json()
    assert check["closed"] is False and {x["key"] for x in check["checks"]} >= {"depreciation", "bank", "drafts", "approvals", "balanced"}
    closed = owner.post("/api/close", json={"month": month(1).strftime("%Y-%m")}).json()
    assert closed["closed"] and closed["closed_until"] == end_of(1).isoformat()
    late = owner.post("/api/journals", json={"date": end_of(1).isoformat(), "memo": "Late", "lines": [
        {"account_id": rent["id"], "debit": 1}, {"account_id": other["id"], "credit": 1}]})
    assert late.json()["detail"]["code"] == "period_closed"
    assert clerk.post("/api/close", json={"month": month(1).strftime("%Y-%m"), "action": "reopen"}).json()["detail"]["code"] == "owners_only"
    reopened = owner.post("/api/close", json={"month": month(1).strftime("%Y-%m"), "action": "reopen"}).json()
    assert reopened["closed"] is False and reopened["closed_until"] == end_of(2).isoformat()
