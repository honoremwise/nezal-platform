"""The till: shifts, sales, payments and change, prescriptions, stock, delivery fees, coupons, shelves."""

import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.db import tenant_session

from .conftest import client_for


def new_id() -> str:
    return str(uuid.uuid4())


@pytest.fixture
def till(kasha):
    c = client_for(kasha)
    branch = c.get("/api/branches").json()[0]["id"]
    drinks = c.post("/api/categories", json={"name": "Drinks"}).json()["id"]
    soda = c.post("/api/products", json={"sku": "SODA", "name": "Soda 50 cl", "unit": "bottle", "price": 1000,
                                         "category_id": drinks}).json()["id"]
    amox = c.post("/api/products", json={"sku": "AMOX", "name": "Amoxicillin", "unit": "box", "price": 3000,
                                         "vat_class": "A", "tracks_lots": True, "needs_prescription": True}).json()["id"]
    c.post("/api/stock/receive", json={"id": new_id(), "branch_id": branch, "lines": [
        {"product_id": soda, "quantity": 24},
        {"product_id": amox, "quantity": 2, "lot_code": "SOON", "expires_on": "2027-01-31"},
        {"product_id": amox, "quantity": 5, "lot_code": "LATE", "expires_on": "2028-01-31"},
    ]})
    shift = c.post("/api/shifts/open", json={"branch_id": branch, "opening_float": 10000}).json()
    return {"c": c, "branch": branch, "drinks": drinks, "soda": soda, "amox": amox, "shift": shift}


def basket(t, *lines, **extra):
    return {"branch_id": t["branch"], "lines": [{"product_id": p, "quantity": q, **more} for p, q, *rest in lines
                                                for more in [rest[0] if rest else {}]], **extra}


def sell(t, *lines, payments=None, **extra):
    body = {**basket(t, *lines, **extra), "id": new_id(), "payments": payments or [{"method": "cash", "amount": 100000}]}
    return t["c"].post("/api/sales", json=body)


def on_hand(t, product):
    return next(r for r in t["c"].get("/api/stock", params={"branch_id": t["branch"]}).json()
                if r["product_id"] == product)


def test_quote_and_a_cash_sale_with_change(till):
    c = till["c"]
    q = c.post("/api/sales/quote", json=basket(till, (till["soda"], 3))).json()
    assert (q["subtotal"], q["vat"], q["total"]) == (3000, 458, 3000)  # 3,000 x 18 / 118

    sale = sell(till, (till["soda"], 3), payments=[{"method": "cash", "amount": 5000}])
    assert sale.status_code == 201, sale.text
    s = sale.json()
    assert s["number"] == "000001" and s["total"] == 3000 and s["change"] == 2000
    assert on_hand(till, till["soda"])["quantity"] == "21"

    shift = c.get("/api/shifts/current", params={"branch_id": till["branch"]}).json()
    assert shift["expected_cash"] == 13000 and shift["sales"] == 1
    closed = c.post(f"/api/shifts/{shift['id']}/close", json={"counted_cash": 12500}).json()
    assert closed["difference"] == -500 and closed["closed_at"]
    assert sell(till, (till["soda"], 1)).json()["detail"]["code"] == "no_open_shift"


def test_payments_must_cover_the_total(till):
    assert sell(till, (till["soda"], 2), payments=[{"method": "cash", "amount": 1500}]).json()["detail"]["code"] == "not_enough_paid"
    over = sell(till, (till["soda"], 2), payments=[{"method": "momo", "amount": 2500, "reference": "MP1"}])
    assert over.json()["detail"]["code"] == "change_only_from_cash"
    split = sell(till, (till["soda"], 2), payments=[{"method": "momo", "amount": 1500, "reference": "MP2"},
                                                     {"method": "cash", "amount": 1000}])
    assert split.status_code == 201 and split.json()["change"] == 500


def test_prescriptions_and_earliest_expiry_first(till):
    no_rx = sell(till, (till["amox"], 3))
    assert no_rx.json()["detail"] == {"code": "prescription_required", "field": "lines.0.prescription_number"}
    ok = sell(till, (till["amox"], 3, {"prescription_number": "RX-881", "prescriber": "Dr Mugisha"}))
    assert ok.status_code == 201, ok.text
    line = ok.json()["lines"][0]
    assert line["prescription_number"] == "RX-881" and line["vat"] == 0  # class A: exempt
    batches = {b["code"]: b["quantity"] for b in on_hand(till, till["amox"])["batches"]}
    assert batches == {"LATE": "4"}  # both SOON boxes went first


def test_expired_batches_never_reach_the_till(kasha, till):
    with tenant_session(kasha.id) as db:  # the SOON batch passes its expiry date
        db.execute(text("UPDATE lots SET expires_on = CURRENT_DATE - 1 WHERE code = 'SOON'"))
        db.commit()
    rx = {"prescription_number": "RX-9", "prescriber": "Dr Uwase"}
    ok = sell(till, (till["amox"], 1, rx))
    assert ok.status_code == 201, ok.text
    assert {b["code"]: b["quantity"] for b in on_hand(till, till["amox"])["batches"]} == {"SOON": "2", "LATE": "4"}
    soon = next(b["id"] for b in on_hand(till, till["amox"])["batches"] if b["code"] == "SOON")
    named = sell(till, (till["amox"], 1, {**rx, "lot_id": soon}))
    assert named.json()["detail"] == {"code": "batch_expired", "field": "lines.0.lot_id"}
    # 4 in date and 2 expired on the shelf: 5 cannot be sold, and the cashier is told why.
    short = sell(till, (till["amox"], 5, rx))
    assert short.json()["detail"]["code"] == "only_expired_stock"
    # Writing the expired boxes off still works.
    gone = till["c"].post("/api/stock/adjust", json={"id": new_id(), "branch_id": till["branch"], "product_id": till["amox"],
                                                     "lot_id": soon, "quantity": -2, "reason": "expired"})
    assert gone.status_code == 201, gone.text


def test_batches_need_an_expiry_date_in_the_future(till):
    c = till["c"]
    missing = c.post("/api/stock/receive", json={"id": new_id(), "branch_id": till["branch"], "lines": [
        {"product_id": till["amox"], "quantity": 1, "lot_code": "NODATE"}]})
    assert missing.json()["detail"] == {"code": "expiry_required", "field": "lines.0.expires_on"}
    old = c.post("/api/stock/receive", json={"id": new_id(), "branch_id": till["branch"], "lines": [
        {"product_id": till["amox"], "quantity": 1, "lot_code": "OLD", "expires_on": "2020-01-31"}]})
    assert old.json()["detail"] == {"code": "already_expired", "field": "lines.0.expires_on"}
    more = c.post("/api/stock/receive", json={"id": new_id(), "branch_id": till["branch"], "lines": [
        {"product_id": till["amox"], "quantity": 1, "lot_code": "LATE"}]})  # a batch already known keeps its date
    assert more.status_code == 201, more.text


def test_no_sale_without_stock_and_nothing_half_done(till):
    short = sell(till, (till["soda"], 2), (till["soda"], 30))
    assert short.status_code == 409 and short.json()["detail"]["code"] == "not_enough_stock"
    assert till["c"].get("/api/sales").json() == []
    assert on_hand(till, till["soda"])["quantity"] == "24"


def test_a_sale_sent_twice_is_recorded_once(till):
    body = {**basket(till, (till["soda"], 1)), "id": new_id(), "payments": [{"method": "cash", "amount": 1000}]}
    assert till["c"].post("/api/sales", json=body).status_code == 201
    assert till["c"].post("/api/sales", json=body).status_code == 200
    assert len(till["c"].get("/api/sales").json()) == 1 and on_hand(till, till["soda"])["quantity"] == "23"


def test_delivery_fee_and_customer(till):
    s = sell(till, (till["soda"], 2), delivery_fee=1500, delivery_address="KG 11 Ave, Kacyiru",
             customer_name="Aline", customer_phone="+250 788 123 456").json()
    assert s["total"] == 3500 and s["delivery_fee"] == 1500 and s["customer_phone"] == "+250788123456"
    receipt = till["c"].get(f"/api/sales/{s['id']}").json()
    assert receipt["delivery_address"] == "KG 11 Ave, Kacyiru" and receipt["business"]["currency"] == "RWF"


def test_coupons(till):
    c = till["c"]
    pct = c.post("/api/coupons", json={"name": "10% off drinks", "code": "drinks10", "kind": "percent", "percent": 10,
                                       "applies_to": "categories", "category_ids": [till["drinks"]]})
    assert pct.status_code == 201, pct.text and pct.json()["code"] == "DRINKS10"
    q = c.post("/api/sales/quote", json=basket(till, (till["soda"], 3), coupon_code="Drinks10")).json()
    assert q["discount"] == 300 and q["total"] == 2700 and q["discounts"][0]["name"] == "10% off drinks"
    # Nothing in the basket it applies to:
    assert c.post("/api/sales/quote", json=basket(till, (till["amox"], 1), coupon_code="DRINKS10")
                  ).json()["detail"]["code"] == "coupon_no_items"
    assert c.post("/api/sales/quote", json=basket(till, (till["soda"], 1), coupon_code="NOPE")
                  ).json()["detail"]["code"] == "coupon_unknown"

    c.post("/api/coupons", json={"name": "2,000 off", "code": "BIG2000", "kind": "amount", "amount": 2000,
                                 "min_spend": 5000, "max_uses": 1, "once_per_customer": True})
    assert c.post("/api/sales/quote", json=basket(till, (till["soda"], 3), coupon_code="BIG2000")
                  ).json()["detail"]["code"] == "coupon_min_spend"
    assert c.post("/api/sales/quote", json=basket(till, (till["soda"], 6), coupon_code="BIG2000")
                  ).json()["detail"]["code"] == "coupon_phone_required"
    used = sell(till, (till["soda"], 6), coupon_code="BIG2000", customer_phone="0788000001")
    assert used.json()["total"] == 4000
    assert sell(till, (till["soda"], 6), coupon_code="BIG2000", customer_phone="0788000002"
                ).json()["detail"]["code"] == "coupon_used_up"


def test_once_per_customer_however_the_phone_is_written(till):
    c = till["c"]
    c.post("/api/coupons", json={"name": "Welcome", "code": "WELCOME", "kind": "percent", "percent": 10,
                                 "once_per_customer": True})
    assert sell(till, (till["soda"], 2), coupon_code="WELCOME", customer_phone="0788 123 456").status_code == 201
    for again in ("+250788123456", "250788123456", "0788123456", "788123456"):
        assert sell(till, (till["soda"], 2), coupon_code="WELCOME", customer_phone=again
                    ).json()["detail"]["code"] == "coupon_once_per_customer", again
    # A saved customer: recognised by who they are, even with another number typed.
    buyer = c.post("/api/customers", json={"name": "Aline", "phone": "0788999000"}).json()
    assert sell(till, (till["soda"], 2), coupon_code="WELCOME", customer_id=buyer["id"]).status_code == 201
    assert sell(till, (till["soda"], 2), coupon_code="WELCOME", customer_id=buyer["id"], customer_phone="0722000111"
                ).json()["detail"]["code"] == "coupon_once_per_customer"
    assert sell(till, (till["soda"], 2), coupon_code="WELCOME", customer_phone="0788000555").status_code == 201


def test_buy_two_get_one_free_applies_by_itself(till):
    c = till["c"]
    c.post("/api/coupons", json={"name": "Soda 2+1", "automatic": True, "kind": "buy_get", "buy_qty": 2, "get_qty": 1,
                                 "applies_to": "products", "product_ids": [till["soda"]]})
    q = c.post("/api/sales/quote", json=basket(till, (till["soda"], 7))).json()
    assert q["discount"] == 2000 and q["total"] == 5000  # 7 bottles: 2 free
    s = sell(till, (till["soda"], 7)).json()
    assert s["discounts"] == [{"name": "Soda 2+1", "code": None, "amount": 2000}]
    listed = c.get("/api/coupons").json()[0]
    assert listed["uses"] == 1 and listed["given"] == 2000


def test_receipts_cannot_be_changed(kasha, till):
    sell(till, (till["soda"], 1))
    for statement in ("UPDATE sales SET total = 1", "DELETE FROM sale_lines", "UPDATE sale_payments SET amount = 1"):
        with tenant_session(kasha.id) as db:
            with pytest.raises(DBAPIError):
                db.execute(text(statement))


def test_other_businesses_and_staff(kasha, simba, till):
    sale = sell(till, (till["soda"], 1)).json()
    assert client_for(simba).get(f"/api/sales/{sale['id']}").status_code == 404
    cashier = client_for(kasha, role="member")
    # Staff sell (with their own shift) but do not manage coupons.
    assert sell({**till, "c": cashier}, (till["soda"], 1)).json()["detail"]["code"] == "no_open_shift"
    cashier.post("/api/shifts/open", json={"branch_id": till["branch"]})
    assert sell({**till, "c": cashier}, (till["soda"], 1)).status_code == 201
    assert cashier.post("/api/coupons", json={"name": "x", "code": "XXX", "kind": "percent", "percent": 5}
                        ).json()["detail"]["code"] == "managers_only"


def test_shelves(till):
    c = till["c"]
    shelved = c.put(f"/api/products/{till['soda']}/shelves", json={"shelves": {till["branch"]: "Aisle 3 · Shelf B"}})
    assert shelved.json()["shelves"][0]["shelf"] == "Aisle 3 · Shelf B"
    assert on_hand(till, till["soda"])["shelf"] == "Aisle 3 · Shelf B"
    assert c.post("/api/sales/quote", json=basket(till, (till["soda"], 1))).json()["lines"][0]["shelf"] == "Aisle 3 · Shelf B"
    cleared = c.put(f"/api/products/{till['soda']}/shelves", json={"shelves": {till["branch"]: ""}})
    assert cleared.json()["shelves"] == []


def test_reports(till, kasha):
    c = till["c"]
    c.post("/api/purchases", json={"supplier_id": c.post("/api/suppliers", json={"name": "Bralirwa"}).json()["id"],
                                   "branch_id": till["branch"], "lines": [{"product_id": till["soda"], "quantity": 10,
                                                                          "unit_cost": 600}]})
    po = c.get("/api/purchases").json()[0]
    c.post(f"/api/purchases/{po['id']}/order")
    line = c.get(f"/api/purchases/{po['id']}").json()["lines"][0]["id"]
    c.post(f"/api/purchases/{po['id']}/receive", json={"id": new_id(), "lines": [{"line_id": line, "quantity": 10}]})

    sell(till, (till["soda"], 3), payments=[{"method": "cash", "amount": 5000}])          # 3,000, change 2,000
    sell(till, (till["soda"], 2), payments=[{"method": "momo", "amount": 2000, "reference": "MP9"}])

    daily = c.get("/api/reports/daily").json()
    assert daily["totals"]["receipts"] == 2 and daily["totals"]["total"] == 5000
    assert daily["rows"][0]["cashier"] == "Aline Uwase"

    pay = {r["method"]: r for r in c.get("/api/reports/payments").json()["rows"]}
    assert pay["cash"]["received"] == 5000 and pay["cash"]["change"] == 2000 and pay["cash"]["net"] == 3000
    assert pay["momo"]["net"] == 2000

    top = c.get("/api/reports/products").json()["rows"][0]
    # 5 bottles: 5,000 incl. 763 VAT -> 4,237 net; cost 5 x 600 = 3,000; profit 1,237
    assert (top["quantity"], top["sales"], top["vat"], top["cost"], top["profit"]) == ("5", 5000, 763, 3000, 1237)

    csv = c.get("/api/reports/products", params={"format": "csv"})
    assert csv.headers["content-type"].startswith("text/csv") and "attachment" in csv.headers["content-disposition"]
    assert "Soda 50 cl" in csv.text
    staff = client_for(kasha, role="member")
    assert staff.get("/api/reports/daily").json()["detail"]["code"] == "managers_only"


def test_delivery_tracking(kasha, till):
    c = till["c"]
    assert sell(till, (till["soda"], 1), delivery_fee=1000).json()["detail"]["code"] == "address_required"
    sale = sell(till, (till["soda"], 2), delivery_fee=1000, delivery_address="KG 11 Ave", customer_name="Aline",
                customer_phone="0788123456").json()
    assert sale["delivery"]["status"] == "waiting"
    d = c.get("/api/deliveries").json()[0]
    assert d["number"] == sale["number"] and d["address"] == "KG 11 Ave" and d["fee"] == 1000

    # A rider is needed before it leaves.
    assert c.post(f"/api/deliveries/{d['id']}", json={"status": "on_the_way"}).json()["detail"]["code"] == "rider_required"
    rider = c.post("/api/riders", json={"name": "Jean Moto", "phone": "0788999000"}).json()
    out = c.post(f"/api/deliveries/{d['id']}", json={"rider_id": rider["id"], "status": "on_the_way"}).json()
    assert out["status"] == "on_the_way" and out["rider"] == "Jean Moto" and out["out_at"]

    # Failing needs a reason; then it can be tried again and delivered.
    assert c.post(f"/api/deliveries/{d['id']}", json={"status": "failed"}).json()["detail"]["code"] == "reason_required"
    c.post(f"/api/deliveries/{d['id']}", json={"status": "failed", "note": "Customer not answering"})
    c.post(f"/api/deliveries/{d['id']}", json={"status": "waiting"})
    c.post(f"/api/deliveries/{d['id']}", json={"status": "on_the_way"})
    cashier = client_for(kasha, role="member")  # cashiers can update deliveries
    done = cashier.post(f"/api/deliveries/{d['id']}", json={"status": "delivered"}).json()
    assert done["status"] == "delivered" and [e["status"] for e in done["events"]] == [
        "waiting", "on_the_way", "failed", "waiting", "on_the_way", "delivered"]
    assert cashier.post(f"/api/deliveries/{d['id']}", json={"status": "waiting"}).json()["detail"]["code"] == "bad_step"
    assert c.get("/api/deliveries").json() == []  # nothing open
    assert c.get(f"/api/sales/{sale['id']}").json()["delivery"]["status"] == "delivered"
    assert cashier.post("/api/riders", json={"name": "X"}).json()["detail"]["code"] == "managers_only"
