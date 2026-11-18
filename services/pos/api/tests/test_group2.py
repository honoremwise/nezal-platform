"""Customers and sales on account, packs, branch prices from a date, held baskets, the dashboard."""

from datetime import timedelta

from app.pricing import today

from .conftest import client_for
from .test_sales import basket, new_id, on_hand, sell, till  # noqa: F401  (till is a fixture)


def cash(amount):
    return [{"method": "cash", "amount": amount}]


# ---------- customers and on account ----------

def test_buying_on_account_up_to_the_limit_and_paying_back(till, kasha):
    c = till["c"]
    cashier = client_for(kasha, role="member")
    made = cashier.post("/api/customers", json={"name": "Hotel Mille Collines", "phone": "0788 123 456",
                                                "credit_limit": 50000})
    assert made.status_code == 201 and made.json()["credit_limit"] == 0  # only owners and admins set limits
    hotel = made.json()["id"]
    assert c.post("/api/customers", json={"name": "Other", "phone": "0788123456"}).json()["detail"]["code"] == "phone_taken"
    assert cashier.patch(f"/api/customers/{hotel}", json={"name": "Hotel", "credit_limit": 9}).status_code == 403
    c.patch(f"/api/customers/{hotel}", json={"name": "Hotel Mille Collines", "phone": "0788123456", "credit_limit": 5000})

    no_customer = sell(till, (till["soda"], 2), payments=[{"method": "account", "amount": 2000}])
    assert no_customer.json()["detail"]["code"] == "customer_required"

    sale = sell(till, (till["soda"], 3), customer_id=hotel, payments=[{"method": "account", "amount": 3000}])
    assert sale.status_code == 201, sale.text
    assert sale.json()["customer_name"] == "Hotel Mille Collines" and sale.json()["customer_phone"] == "0788123456"
    over = sell(till, (till["soda"], 3), customer_id=hotel, payments=[{"method": "account", "amount": 3000}])
    assert over.json()["detail"]["code"] == "over_credit_limit"  # 3,000 owed + 3,000 > 5,000
    part = sell(till, (till["soda"], 3), customer_id=hotel,
                payments=[{"method": "account", "amount": 2000}, {"method": "cash", "amount": 1000}])
    assert part.status_code == 201

    found = c.get("/api/customers", params={"q": "0788 123"}).json()
    assert [(x["name"], x["balance"], x["available"]) for x in found] == [("Hotel Mille Collines", 5000, 0)]
    assert c.get("/api/customers/summary").json() == {"customers_owing": 1, "total_owed": 5000}

    payment = {"id": new_id(), "branch_id": till["branch"], "method": "cash", "amount": 6000}
    assert c.post(f"/api/customers/{hotel}/payments", json=payment).json()["detail"]["code"] == "more_than_owed"
    paid = c.post(f"/api/customers/{hotel}/payments", json={**payment, "amount": 4000})
    assert paid.status_code == 201 and paid.json()["balance"] == 1000
    assert c.post(f"/api/customers/{hotel}/payments", json={**payment, "amount": 4000}).status_code == 200  # once

    shift = c.get("/api/shifts/current", params={"branch_id": till["branch"]}).json()
    assert shift["debt_cash"] == 4000 and shift["expected_cash"] == 10000 + 1000 + 4000

    statement = c.get(f"/api/customers/{hotel}").json()
    assert [(e["kind"], e["amount"], e["balance"]) for e in statement["entries"]] == [
        ("sale", 3000, 3000), ("sale", 2000, 5000), ("payment", -4000, 1000)]
    assert [s["number"] for s in c.get("/api/sales", params={"customer_id": hotel}).json()] == ["000002", "000001"]

    report = c.get("/api/reports/payments").json()["rows"]
    assert {r["method"]: (r["received"], r["debt_payments"], r["net"]) for r in report} == {
        "account": (5000, 0, 5000), "cash": (1000, 4000, 5000)}


def test_a_return_can_go_back_on_the_account(till):
    c = till["c"]
    hotel = c.post("/api/customers", json={"name": "Hotel", "credit_limit": 10000}).json()["id"]
    sale = sell(till, (till["soda"], 4), customer_id=hotel, payments=[{"method": "account", "amount": 4000}]).json()
    walk_in = sell(till, (till["soda"], 1)).json()
    line = sale["lines"][0]
    back = c.post("/api/returns", json={"id": new_id(), "sale_id": sale["id"], "reason": "Too many",
                                        "refund_method": "account",
                                        "lines": [{"sale_line_id": c.get(f"/api/sales/{sale['id']}/returnable").json()[0]["sale_line_id"],
                                                   "quantity": 1}]})
    assert back.status_code == 201 and back.json()["status"] == "approved", back.text
    assert line["quantity"] == "4"
    assert c.get(f"/api/customers/{hotel}").json()["balance"] == 3000
    no_account = c.post("/api/returns", json={
        "id": new_id(), "sale_id": walk_in["id"], "reason": "x", "refund_method": "account",
        "lines": [{"sale_line_id": c.get(f"/api/sales/{walk_in['id']}/returnable").json()[0]["sale_line_id"],
                   "quantity": 1}]})
    assert no_account.json()["detail"]["code"] == "customer_required"


def test_customers_stay_in_their_own_business(till, simba):
    till["c"].post("/api/customers", json={"name": "Kasha's customer"})
    assert client_for(simba).get("/api/customers").json() == []


# ---------- packs ----------

def test_selling_and_buying_by_the_pack(till):
    c, soda = till["c"], till["soda"]
    crate = c.post(f"/api/products/{soda}/packs", json={"name": "Crate of 12", "size": 12, "barcode": "CRATE12"})
    assert crate.status_code == 201, crate.text
    assert crate.json()["gross"] == 12000  # 12 x 1,000 when it has no price of its own
    six = c.post(f"/api/products/{soda}/packs", json={"name": "Six-pack", "size": 6, "price": 5500}).json()
    assert six["gross"] == 5500
    assert c.post(f"/api/products/{soda}/packs", json={"name": "Half", "size": 1.5}).json()["detail"]["code"] == "whole_numbers_only"
    c.patch(f"/api/products/{soda}", json={"sku": "SODA", "name": "Soda 50 cl", "unit": "bottle", "price": 1000,
                                           "barcode": "SODA1", "category_id": till["drinks"]})
    clash = c.post(f"/api/products/{soda}/packs", json={"name": "Dup", "size": 2, "barcode": "SODA1"})
    assert clash.json()["detail"]["code"] == "barcode_taken"

    scanned = c.get("/api/scan", params={"code": "CRATE12", "branch_id": till["branch"]}).json()
    assert scanned["product"]["id"] == soda and scanned["pack"]["name"] == "Crate of 12"
    assert [p["name"] for p in c.get(f"/api/products/{soda}").json()["packs"]] == ["Six-pack", "Crate of 12"]

    q = c.post("/api/sales/quote", json=basket(till, (soda, 1, {"pack_id": six["id"]}), (soda, 2))).json()
    assert [(l["pack_name"], l["quantity"], l["base_quantity"], l["total"]) for l in q["lines"]] == [
        ("Six-pack", "1", "6", 5500), (None, "2", "2", 2000)]
    assert q["total"] == 7500
    too_many = sell(till, (soda, 3, {"pack_id": crate.json()["id"]}))
    assert too_many.json()["detail"]["code"] == "not_enough_stock"  # 36 bottles, 24 on hand
    sale = sell(till, (soda, 1, {"pack_id": crate.json()["id"]}), (soda, 1, {"pack_id": six["id"]}))
    assert sale.status_code == 201, sale.text
    assert [(l["pack_name"], l["packs"], l["quantity"], l["unit_price"]) for l in sale.json()["lines"]] == [
        ("Crate of 12", "1", "12", 12000), ("Six-pack", "1", "6", 5500)]
    assert on_hand(till, soda)["quantity"] == "6"

    supplier = c.post("/api/suppliers", json={"name": "Bralirwa"}).json()["id"]
    order = c.post("/api/purchases", json={"supplier_id": supplier, "branch_id": till["branch"], "lines": [
        {"product_id": soda, "quantity": 5, "unit_cost": 7000, "pack_id": crate.json()["id"]}]})
    assert order.status_code == 201, order.text
    line = order.json()["lines"][0]
    assert (line["quantity"], line["packs"], line["pack_cost"], line["unit_cost"], line["amount"]) == ("60", "5", 7000, 583, 35000)
    assert order.json()["total"] == 35000


# ---------- prices by branch and date ----------

def test_branch_prices_from_a_date(till):
    c, soda = till["c"], till["soda"]
    other = c.post("/api/branches", json={"name": "Kimironko"}).json()["id"]
    now = today()
    assert c.post(f"/api/products/{soda}/prices", json={"price": 900, "starts_on": str(now - timedelta(days=1))}
                  ).json()["detail"]["code"] == "date_in_past"
    c.post(f"/api/products/{soda}/prices", json={"price": 1200, "starts_on": str(now)})  # every branch
    here = c.post(f"/api/products/{soda}/prices", json={"branch_id": till["branch"], "price": 1100, "starts_on": str(now)})
    assert here.status_code == 201 and here.json()["started"] is True
    later = c.post(f"/api/products/{soda}/prices", json={"price": 1500, "starts_on": str(now + timedelta(days=7))}).json()
    assert later["started"] is False

    prices = c.get(f"/api/products/{soda}/prices").json()
    assert {p["branch_id"]: p["price"] for p in prices["now"]} == {other: 1200, till["branch"]: 1100}
    assert c.post("/api/sales/quote", json=basket(till, (soda, 2))).json()["total"] == 2200  # this branch's own price
    assert c.delete(f"/api/products/{soda}/prices/{here.json()['id']}").json()["detail"]["code"] == "price_started"
    assert c.delete(f"/api/products/{soda}/prices/{later['id']}").status_code == 204


# ---------- held baskets ----------

def test_hold_and_resume_a_basket(till, kasha):
    c = till["c"]
    held = c.post("/api/held", json={**basket(till, (till["soda"], 2)), "label": "Lady in red"})
    assert held.status_code == 201 and held.json()["total"] == 2000 and held.json()["items"] == 1
    other_cashier = client_for(kasha, role="member")
    assert [h["label"] for h in other_cashier.get("/api/held", params={"branch_id": till["branch"]}).json()] == ["Lady in red"]
    resumed = other_cashier.post(f"/api/held/{held.json()['id']}/resume")
    assert resumed.status_code == 200 and resumed.json()["basket"]["lines"][0]["product_id"] == till["soda"]
    assert c.post(f"/api/held/{held.json()['id']}/resume").status_code == 404
    assert c.get("/api/held", params={"branch_id": till["branch"]}).json() == []


# ---------- dashboard ----------

def test_the_owners_dashboard(till, kasha):
    c = till["c"]
    hotel = c.post("/api/customers", json={"name": "Hotel", "credit_limit": 10000}).json()["id"]
    sell(till, (till["soda"], 2), payments=cash(5000))
    sell(till, (till["soda"], 1), customer_id=hotel, payments=[{"method": "account", "amount": 1000}])
    c.patch(f"/api/products/{till['soda']}", json={"sku": "SODA", "name": "Soda 50 cl", "unit": "bottle", "price": 1000,
                                                    "reorder_level": 30, "category_id": till["drinks"]})
    d = c.get("/api/dashboard").json()
    assert d["today"]["receipts"] == 2 and d["today"]["sales"] == 3000 and d["yesterday"]["sales"] == 0
    assert len(d["series"]) == 30 and d["series"][-1] == {"day": str(today()), "sales": 3000}
    assert d["top_products"][0]["name"] == "Soda 50 cl" and d["top_products"][0]["quantity"] == "3"
    assert d["payments_today"] == {"cash": 2000, "account": 1000}
    assert d["debtors"] == {"customers": 1, "total": 1000}
    assert d["low_stock"] == 1 and len(d["open_shifts"]) == 1
    assert client_for(kasha, role="member").get("/api/dashboard").status_code == 403
