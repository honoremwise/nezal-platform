"""Warehouses and bins, manufacturing, service management, orders in other currencies, group eliminations, webhooks,
the approvals count and approvals emailed by role. Every number is checked."""

import hashlib
import hmac
import json
import uuid
from datetime import date, timedelta

import httpx

from app import events, webhooks

from .conftest import client_for
from .test_finance import acc, customer

TODAY = date.today()
D1 = (TODAY - timedelta(days=10)).isoformat()
D2 = (TODAY - timedelta(days=5)).isoformat()
D3 = TODAY.isoformat()


def bal(c, key):
    return next(a for a in c.get("/api/accounts").json() if a["key"] == key)["balance"]


def code_of(c, key):
    return next(a for a in c.get("/api/accounts").json() if a["key"] == key)["code"]


def product(c, name, cost, price=None, reorder=None):
    item = c.post("/api/items", json={"name": name, "kind": "product", "purchase_price": cost, "sale_price": price or cost * 2,
                                      "track_stock": True, "reorder_level": reorder}).json()
    assert item["track_stock"], item
    return item


def opening(c, item, qty, unit, **where):
    r = c.post("/api/stock/adjust", json={"item_id": item["id"], "date": D1, "counted": qty, "unit_cost": unit, "opening": True,
                                          "reason": "Opening stock", **where})
    assert r.status_code == 200, r.text
    return r.json()


def where(c, item):
    return {(w["code"], w["bin"]): w["quantity"] for w in c.get(f"/api/stock/{item['id']}/where").json()}


def stock_of(c, item):
    return next(i for i in c.get("/api/stock").json()["items"] if i["id"] == item["id"])


def balanced(c):
    tb = c.get("/api/reports/trial-balance").json()
    assert tb["debit"] == tb["credit"]


# ---------- warehouses ----------

def test_locations_bins_transfers_counts_and_planning(kasha):
    c = client_for(kasha)
    locations = c.get("/api/locations").json()
    assert [(x["code"], x["is_default"]) for x in locations] == [("MAIN", True)]
    main = locations[0]
    wh2 = c.post("/api/locations", json={"code": "wh2", "name": "Gikondo warehouse", "uses_bins": True}).json()
    assert wh2["code"] == "WH2" and not wh2["is_default"]
    assert c.post("/api/locations", json={"code": "WH2", "name": "Again"}).json()["detail"]["code"] == "duplicate_code"
    wh2 = c.post(f"/api/locations/{wh2['id']}/bins", json=[{"code": "a-01"}, {"code": "A-02", "note": "Top shelf"}]).json()
    assert [b["code"] for b in wh2["bins"]] == ["A-01", "A-02"]

    cement = product(c, "Cement 50 kg", 10_000, 15_000, reorder=100)
    opening(c, cement, 100, 10_000)
    assert where(c, cement) == {("MAIN", None): 100}

    # 30 bags to the warehouse's bin A-01: the value and the books do not change.
    bad = c.post("/api/stock/transfer", json={"item_id": cement["id"], "quantity": 30, "date": D2, "from_location_id": main["id"],
                                              "to_location_id": wh2["id"], "to_bin": "Z-99"})
    assert bad.json()["detail"] == {"code": "invalid", "field": "to_bin"}
    moved = c.post("/api/stock/transfer", json={"item_id": cement["id"], "quantity": 30, "date": D2, "from_location_id": main["id"],
                                                "to_location_id": wh2["id"], "to_bin": "A-01"})
    assert moved.status_code == 200, moved.text
    assert where(c, cement) == {("MAIN", None): 70, ("WH2", "A-01"): 30}
    s = stock_of(c, cement)
    assert (s["on_hand"], s["value"]) == (100, 1_000_000) and bal(c, "stock") == 1_000_000
    assert c.post("/api/stock/transfer", json={"item_id": cement["id"], "quantity": 31, "date": D2, "from_location_id": wh2["id"],
                                               "from_bin": "A-01", "to_location_id": main["id"]}).json()["detail"]["code"] == "not_enough_stock_here"
    here = c.get("/api/stock", params={"location_id": wh2["id"]}).json()["items"]
    assert here[0]["here"] == 30 and here[0]["on_hand"] == 100

    # Sold from the warehouse: more than it holds is refused (though the company has 100).
    buyer = customer(c, "Kigali Builders")
    inv = c.post("/api/invoices", json={"contact_id": buyer["id"], "date": D3, "location_id": wh2["id"],
                                        "lines": [{"item_id": cement["id"], "quantity": 40}]}).json()
    assert inv["location_id"] == wh2["id"]
    refused = c.post(f"/api/invoices/{inv['id']}/approve").json()["detail"]
    assert (refused["code"], refused["location"], refused["on_hand"]) == ("not_enough_stock_here", "Gikondo warehouse", 30)
    inv = c.put(f"/api/invoices/{inv['id']}", json={"contact_id": buyer["id"], "date": D3, "location_id": wh2["id"],
                                                     "lines": [{"item_id": cement["id"], "quantity": 25}]}).json()
    assert c.post(f"/api/invoices/{inv['id']}/approve").json()["status"] == "open"
    assert where(c, cement) == {("MAIN", None): 70, ("WH2", "A-01"): 5}
    assert bal(c, "cogs") == 250_000 and bal(c, "stock") == 750_000

    # A count at the bin: 3 found where the books say 5.
    counted = c.post("/api/stock/adjust", json={"item_id": cement["id"], "date": D3, "counted": 3, "reason": "Torn bags",
                                                "location_id": wh2["id"], "bin": "A-01"})
    assert counted.json()["on_hand"] == 73
    assert where(c, cement) == {("MAIN", None): 70, ("WH2", "A-01"): 3} and bal(c, "stock_adjust") == 20_000

    # A purchase order received straight into bin A-02.
    vendor = customer(c, "Cimerwa", kind="vendor")
    po = c.post("/api/orders", json={"kind": "purchase_order", "contact_id": vendor["id"], "date": D3, "location_id": wh2["id"],
                                     "lines": [{"item_id": cement["id"], "quantity": 10, "unit_price": 11_000}]}).json()
    assert po["location_id"] == wh2["id"]
    c.post(f"/api/orders/{po['id']}/status", json={"status": "open"})
    got = c.post(f"/api/orders/{po['id']}/receive", json={"date": D3, "bin": "A-02",
                                                           "lines": [{"line_id": po["lines"][0]["id"], "quantity": 10}]})
    assert got.status_code == 200, got.text
    assert where(c, cement) == {("MAIN", None): 70, ("WH2", "A-01"): 3, ("WH2", "A-02"): 10}
    at = c.get(f"/api/locations/{wh2['id']}/stock").json()
    assert [(r["bin"], r["quantity"]) for r in at["rows"]] == [("A-01", 3), ("A-02", 10)]
    assert bal(c, "stock") == stock_of(c, cement)["value"] == 730_000 + 110_000

    # What to buy: 83 bags, reorder at 100: up to twice the level.
    plan = c.get("/api/stock/plan").json()
    assert [(p["name"], p["suggest"], p["quantity"]) for p in plan] == [("Cement 50 kg", "buy", 117)]
    moves = c.get("/api/stock/moves", params={"location_id": wh2["id"]}).json()
    assert {m["kind"] for m in moves} == {"transfer", "sale", "adjust", "receipt"}

    # A location with stock cannot be switched off; the default cannot either.
    assert c.put(f"/api/locations/{wh2['id']}", json={"code": "WH2", "name": "Gikondo warehouse", "uses_bins": True,
                                                       "is_active": False}).json()["detail"]["code"] == "location_has_stock"
    balanced(c)


# ---------- manufacturing ----------

def test_bill_of_materials_production_and_undo(kasha):
    c = client_for(kasha)
    flour, sugar = product(c, "Flour kg", 1_000), product(c, "Sugar kg", 2_000)
    cake = product(c, "Cake", 3_000, 5_000)
    opening(c, flour, 100, 1_000)
    opening(c, sugar, 50, 2_000)
    bom = c.put(f"/api/boms/{cake['id']}", json={"output_quantity": 10, "labour_cost": 5_000, "overhead_cost": 3_000, "lines": [
        {"item_id": flour["id"], "quantity": 5}, {"item_id": sugar["id"], "quantity": 2, "scrap_percent": 10}]}).json()
    assert (bom["materials_cost"], bom["batch_cost"], bom["unit_cost"], bom["can_make"]) == (9_400, 17_400, 1_740, 200)
    assert c.put(f"/api/boms/{flour['id']}", json={"lines": [{"item_id": cake["id"], "quantity": 1}]}).json()["detail"]["code"] == "bom_loop"
    assert c.post("/api/production", json={"item_id": flour["id"], "quantity": 1, "date": D3}).json()["detail"]["code"] == "no_bom"

    po = c.post("/api/production", json={"item_id": cake["id"], "quantity": 20, "date": D3}).json()
    assert po["status"] == "planned" and (po["labour_cost"], po["overhead_cost"]) == (10_000, 6_000)
    assert [(x["name"], x["quantity"], x["available"]) for x in po["components"]] == [("Flour kg", 10, 100), ("Sugar kg", 4.4, 50)]
    assert po["estimated_cost"] == 34_800
    assert c.post(f"/api/production/{po['id']}/status", json={"status": "released"}).json()["status"] == "released"
    done = c.post(f"/api/production/{po['id']}/finish", json={"date": D3}).json()
    assert (done["status"], done["produced"], done["consumed_value"], done["output_value"]) == ("finished", 20, 18_800, 34_800)
    s = stock_of(c, cake)
    assert (s["on_hand"], s["value"], s["avg_cost"]) == (20, 34_800, 1_740)
    assert stock_of(c, flour)["on_hand"] == 90 and stock_of(c, sugar)["on_hand"] == 45.6
    assert bal(c, "stock") == 216_000 and bal(c, "production_applied") == -16_000
    journal = c.get(f"/api/journals/{done['journal_id']}").json()
    assert journal["source"] == "production"
    balanced(c)

    # Taken back: everything as before, the order cancelled.
    undone = c.post(f"/api/production/{po['id']}/undo").json()
    assert undone["status"] == "cancelled" and stock_of(c, cake)["on_hand"] == 0
    assert stock_of(c, flour)["on_hand"] == 100 and stock_of(c, sugar)["on_hand"] == 50
    assert bal(c, "stock") == 200_000 and bal(c, "production_applied") == 0

    # Less made than planned, with the components really used.
    po2 = c.post("/api/production", json={"item_id": cake["id"], "quantity": 10, "date": D3}).json()
    made = c.post(f"/api/production/{po2['id']}/finish", json={"date": D3, "produced": 8, "used": [
        {"item_id": flour["id"], "quantity": 6}, {"item_id": sugar["id"], "quantity": 2}]}).json()
    # 6,000 + 4,000 of materials, labour and overhead for 8 of 10: 6,400.
    assert (made["produced"], made["consumed_value"], made["labour_cost"] + made["overhead_cost"], made["output_value"]) == (8, 10_000, 6_400, 16_400)
    too_many = c.post("/api/production", json={"item_id": cake["id"], "quantity": 1000, "date": D3}).json()
    assert c.post(f"/api/production/{too_many['id']}/finish", json={"date": D3}).json()["detail"]["code"] == "not_enough_stock"
    balanced(c)


# ---------- service management ----------

def test_service_items_contracts_orders_and_invoices(kasha):
    from app.routes.service import add_months

    c = client_for(kasha)
    hotel = customer(c, "Serena Hotel")
    generator = c.post("/api/service/items", json={"contact_id": hotel["id"], "name": "Generator 20 kVA", "serial": "GEN-77",
                                                   "warranty_until": (TODAY - timedelta(days=1)).isoformat()}).json()
    printer = c.post("/api/service/items", json={"contact_id": hotel["id"], "name": "Printer", "serial": "HP-1",
                                                 "warranty_until": (TODAY + timedelta(days=200)).isoformat()}).json()
    assert generator["covered"] is None and printer["covered"] == "warranty"
    starts = add_months(TODAY, -2)
    contract = c.post("/api/service/contracts", json={"contact_id": hotel["id"], "description": "Generator maintenance",
                                                      "starts": starts.isoformat(), "period": "monthly", "price": 100_000,
                                                      "covers_labour": True, "item_ids": [generator["id"]]}).json()
    assert contract["next_invoice"] == starts.isoformat()
    assert c.get(f"/api/service/items/{generator['id']}").json()["covered"] == "contract"

    oil = product(c, "Oil filter", 8_000, 20_000)
    opening(c, oil, 5, 8_000)
    order = c.post("/api/service/orders", json={"contact_id": hotel["id"], "service_item_id": generator["id"], "date": D3,
                                                "problem": "Will not start", "priority": "urgent", "assigned_to": "tech@kasha.rw",
                                                "lines": [{"kind": "labour", "description": "Repair", "quantity": 2, "unit_price": 15_000},
                                                          {"kind": "part", "item_id": oil["id"], "quantity": 1}]})
    assert order.status_code == 201, order.text
    order = order.json()
    assert order["covered"] == "contract" and [x["billable"] for x in order["lines"]] == [False, True]
    assert (order["total"], order["billable"]) == (50_000, 20_000)
    assert c.post(f"/api/service/orders/{order['id']}/invoice", json={}).json()["detail"]["code"] == "status_not_allowed"
    done = c.post(f"/api/service/orders/{order['id']}/finish", json={"date": D3, "resolution": "Replaced the oil filter"}).json()
    assert done["status"] == "finished" and stock_of(c, oil)["on_hand"] == 4 and bal(c, "cogs") == 8_000
    billed = c.post(f"/api/service/orders/{order['id']}/invoice", json={}).json()
    assert billed["status"] == "invoiced" and billed["invoice"]["total"] == 20_000
    inv = c.get(f"/api/invoices/{billed['invoice']['id']}").json()
    assert [(x["description"], x["unit_price"]) for x in inv["lines"]] == [("Oil filter", 20_000)] and inv["status"] == "draft"
    assert c.post(f"/api/invoices/{inv['id']}/approve").json()["status"] == "open"
    assert stock_of(c, oil)["on_hand"] == 4  # the part left stock once, when the order was finished

    under_warranty = c.post("/api/service/orders", json={"contact_id": hotel["id"], "service_item_id": printer["id"], "date": D3,
                                                         "problem": "Paper jam", "lines": [{"description": "Visit", "unit_price": 10_000}]}).json()
    assert under_warranty["covered"] == "warranty" and under_warranty["billable"] == 0
    c.post(f"/api/service/orders/{under_warranty['id']}/finish", json={"date": D3, "resolution": "Cleaned"})
    assert c.post(f"/api/service/orders/{under_warranty['id']}/invoice", json={}).json()["detail"]["code"] == "nothing_to_bill"

    # The contract's three months so far are invoiced (as drafts), once.
    due = c.post("/api/service/contracts/invoice-due", json={}).json()["invoices"]
    second = add_months(starts, 1)
    third = add_months(second, 1)
    assert [x["date"] for x in due] == [starts.isoformat(), second.isoformat(), third.isoformat()]
    assert {x["total"] for x in due} == {100_000}
    assert c.post("/api/service/contracts/invoice-due", json={}).json()["invoices"] == []
    assert c.get("/api/service/contracts").json()["contracts"][0]["next_invoice"] == add_months(third, 1).isoformat()
    assert [o["number"] for o in c.get("/api/service/orders", params={"status": "all"}).json()] == [2, 1]
    balanced(c)


# ---------- orders in other currencies ----------

def test_purchase_order_in_dollars(kasha):
    c = client_for(kasha)
    c.post("/api/currencies/rates", json={"currency": "USD", "day": D1, "rate": 1300})
    c.post("/api/currencies/rates", json={"currency": "USD", "day": D2, "rate": 1350})
    dell = c.post("/api/contacts", json={"kind": "vendor", "name": "Dell Dubai", "currency": "USD"}).json()
    laptop = product(c, "Laptop", 1_300_000)
    po = c.post("/api/orders", json={"kind": "purchase_order", "contact_id": dell["id"], "date": D1,
                                     "lines": [{"item_id": laptop["id"], "quantity": 2, "unit_price": 1_000}]}).json()
    assert (po["currency"], po["rate"], po["total"]) == ("USD", 1300.0, 2_000)
    c.post(f"/api/orders/{po['id']}/status", json={"status": "open"})
    c.post(f"/api/orders/{po['id']}/receive", json={"date": D1, "lines": [{"line_id": po["lines"][0]["id"], "quantity": 2}]})
    assert stock_of(c, laptop)["value"] == 2_600_000 and bal(c, "grni") == 2_600_000

    # Billed at the rate of the bill's day: the dollar went up, so did the laptops' cost.
    made = c.post(f"/api/orders/{po['id']}/convert", json={"to": "bill", "date": D2}).json()
    bill = c.get(f"/api/bills/{made['id']}").json()
    assert (bill["currency"], bill["rate"], bill["total"]) == ("USD", 1350.0, 2_000)
    assert c.post(f"/api/bills/{bill['id']}/approve").json()["status"] == "open"
    assert bal(c, "grni") == 0 and bal(c, "payable") == 2_700_000
    assert stock_of(c, laptop)["value"] == bal(c, "stock") == 2_700_000

    # A quote in dollars becomes a sales order and an invoice in dollars.
    buyer = c.post("/api/contacts", json={"kind": "customer", "name": "UN Kigali", "currency": "USD"}).json()
    quote = c.post("/api/orders", json={"kind": "quote", "contact_id": buyer["id"], "date": D2,
                                        "lines": [{"item_id": laptop["id"], "quantity": 1, "unit_price": 1_500}]}).json()
    assert quote["currency"] == "USD"
    so = c.post(f"/api/orders/{quote['id']}/convert", json={"to": "sales_order", "date": D2}).json()
    assert c.get(f"/api/orders/{so['id']}").json()["currency"] == "USD"
    inv = c.post(f"/api/orders/{so['id']}/convert", json={"to": "invoice", "date": D2}).json()
    sold = c.post(f"/api/invoices/{inv['id']}/approve").json()
    assert (sold["currency"], sold["total"], sold["base_total"]) == ("USD", 1_500, 2_025_000)
    assert bal(c, "cogs") == 1_350_000
    balanced(c)


# ---------- group eliminations ----------

def test_group_reports_take_out_sales_between_the_companies(kasha, simba):
    parent, child = client_for(kasha), client_for(simba)
    events.handle({"id": str(uuid.uuid4()), "kind": "identity.group.changed", "org_id": str(kasha.id),
                   "data": {"parent_slug": kasha.slug, "members": [{"org_id": str(simba.id), "slug": simba.slug, "name": "Simba Stores"}]}})
    to_simba = parent.post("/api/contacts", json={"kind": "customer", "name": "Simba Stores", "group_company_id": str(simba.id)}).json()
    assert to_simba["group_company_id"] == str(simba.id)
    from_kasha = child.post("/api/contacts", json={"kind": "vendor", "name": "Kasha Rwanda", "group_company_id": str(kasha.id)}).json()
    outsider = parent.post("/api/contacts", json={"kind": "customer", "name": "Kigali Hotels"}).json()
    for contact, amount in ((to_simba, 500_000), (outsider, 200_000)):
        inv = parent.post("/api/invoices", json={"contact_id": contact["id"], "date": D2, "lines": [{"description": "Consulting", "unit_price": amount}]}).json()
        parent.post(f"/api/invoices/{inv['id']}/approve")
    office = acc(child, "6400")
    bill = child.post("/api/bills", json={"contact_id": from_kasha["id"], "date": D2,
                                          "lines": [{"description": "Consulting", "unit_price": 500_000, "account_id": office["id"]}]}).json()
    child.post(f"/api/bills/{bill['id']}/approve")

    pnl = parent.get("/api/reports/group").json()
    sales = next(r for r in pnl["rows"] if r["code"] == "4000")
    assert (sales["values"], sales["elimination"], sales["total"]) == ([700_000, 0], -500_000, 200_000)
    costs = next(r for r in pnl["rows"] if r["code"] == "6400")
    assert (costs["values"], costs["elimination"], costs["total"]) == ([0, 500_000], -500_000, 0)
    assert pnl["net_profit"] == {"values": [700_000, -500_000], "elimination": 0, "total": 200_000}
    assert pnl["companies"][0]["within_group"] == {"sold": 500_000, "bought": 0}

    bs = parent.get("/api/reports/group", params={"report": "balance-sheet"}).json()
    owed = next(r for r in bs["rows"] if r["code"] == code_of(parent, "receivable"))
    assert (owed["values"], owed["elimination"], owed["total"]) == ([700_000, 0], -500_000, 200_000)
    owing = next(r for r in bs["rows"] if r["code"] == code_of(child, "payable"))
    assert (owing["values"], owing["elimination"], owing["total"]) == ([0, 500_000], -500_000, 0)
    assert bs["balanced"] and bs["elimination_difference"] == 0

    # Simba pays half: what one side says is owed and the other owes no longer match until Kasha records it.
    bank = acc(child, "1000")
    child.post(f"/api/bills/{bill['id']}/payments", json={"date": D3, "amount": 250_000, "account_id": bank["id"]})
    bs = parent.get("/api/reports/group", params={"report": "balance-sheet"}).json()
    assert bs["elimination_difference"] == -250_000


# ---------- webhooks ----------

def test_webhooks_are_signed_sent_and_tried_again(kasha):
    from app.models import WEBHOOK_EVENTS

    c = client_for(kasha)
    clerk = client_for(kasha, role="member", email="clerk@kasha.rw", name="Claire Clerk", app_role="manager")
    assert clerk.get("/api/webhooks").json()["detail"]["code"] == "owners_only"
    assert c.post("/api/webhooks", json={"url": "ftp://x.example.com/hook"}).json()["detail"]["code"] == "webhook_url"
    assert c.post("/api/webhooks", json={"url": "https://erp.example.com/hook", "events": ["no.such"]}).json()["detail"]["code"] == "invalid"
    good = c.post("/api/webhooks", json={"url": "https://erp.example.com/hook", "events": ["invoice.approved", "stock.low"]}).json()
    assert good["secret"].startswith("whsec_") and "secret" not in c.get("/api/webhooks").json()["webhooks"][0]
    bad = c.post("/api/webhooks", json={"url": "https://down.example.com/hook"}).json()  # every event
    assert set(c.get("/api/webhooks").json()["events"]) == set(WEBHOOK_EVENTS)

    buyer = customer(c, "Kigali Builders")
    cement = product(c, "Cement", 10_000, 15_000, reorder=5)
    opening(c, cement, 8, 10_000)
    inv = c.post("/api/invoices", json={"contact_id": buyer["id"], "date": D3, "lines": [{"item_id": cement["id"], "quantity": 4}]}).json()
    c.post(f"/api/invoices/{inv['id']}/approve")

    seen = []

    def answer(request: httpx.Request) -> httpx.Response:
        body = request.content
        seen.append((request.url.host, request.headers["X-Nezal-Event"], json.loads(body), request.headers["X-Nezal-Signature"], body))
        return httpx.Response(200 if request.url.host == "erp.example.com" else 503)

    tried = webhooks.deliver_pending(httpx.Client(transport=httpx.MockTransport(answer)))
    to_erp = [s for s in seen if s[0] == "erp.example.com"]
    assert sorted(e for _, e, *_ in to_erp) == ["invoice.approved", "stock.low"]
    approved = next(s for s in to_erp if s[1] == "invoice.approved")
    payload = approved[2]
    assert (payload["resource"], payload["business"], payload["data"]["number"]) == (f"/api/invoices/{inv['id']}", "kasha", inv["number"])
    t, v1 = (p.split("=", 1)[1] for p in approved[3].split(","))
    assert v1 == hmac.new(good["secret"].encode(), f"{t}.".encode() + approved[4], hashlib.sha256).hexdigest()
    low = next(s for s in to_erp if s[1] == "stock.low")[2]
    assert (low["data"]["item"], low["data"]["on_hand"]) == ("Cement", 4)
    # The other address got every event (stock counted, contact saved...) and did not answer: tried again later.
    to_down = {e for h, e, *_ in seen if h == "down.example.com"}
    assert {"invoice.approved", "stock.low", "stock.adjusted", "contact.saved"} <= to_down
    assert tried == len(seen)
    sent = c.get(f"/api/webhooks/{good['id']}/deliveries").json()
    assert {d["status"] for d in sent} == {"sent"} and {d["response_code"] for d in sent} == {200}
    waiting = c.get(f"/api/webhooks/{bad['id']}/deliveries").json()
    assert {(d["status"], d["attempts"], d["response_code"]) for d in waiting} == {("pending", 1, 503)}
    assert all(d["next_try_at"] for d in waiting)
    assert webhooks.deliver_pending(httpx.Client(transport=httpx.MockTransport(answer))) == 0  # not due yet
    assert c.get("/api/webhooks").json()["webhooks"][1]["failures"] == len(waiting)

    # A test ping, and a delivery sent again on request.
    assert c.post(f"/api/webhooks/{good['id']}/test").status_code == 202
    seen.clear()
    webhooks.deliver_pending(httpx.Client(transport=httpx.MockTransport(answer)))
    assert [e for _, e, *_ in seen] == ["ping"]
    again = c.post(f"/api/webhooks/{good['id']}/deliveries/{sent[0]['id']}/resend").json()
    assert again["status"] == "pending"
    rotated = c.post(f"/api/webhooks/{good['id']}/secret").json()
    assert rotated["secret"] != good["secret"]
    paused = c.put(f"/api/webhooks/{good['id']}", json={"url": good["url"], "events": [], "is_active": False}).json()
    assert not paused["is_active"]
    assert c.delete(f"/api/webhooks/{bad['id']}").status_code == 204


def test_signature_helper():
    body = b'{"a":1}'
    assert webhooks.sign("s3cret", body, 1700000000) == "t=1700000000,v1=" + hmac.new(b"s3cret", b"1700000000." + body, hashlib.sha256).hexdigest()


# ---------- approvals: the count, and emails by role ----------

def test_approvals_count_and_role_emails(kasha, outbox):
    owner = client_for(kasha)
    client_for(kasha, role="admin", email="boss@kasha.rw", name="Bosco Boss")  # signed in once
    clerk = client_for(kasha, role="member", email="clerk@kasha.rw", name="Claire Clerk", app_role="manager")
    # Someone added in the Nezal account (never signed in to Finance yet), and someone who lost access.
    events.handle({"id": str(uuid.uuid4()), "kind": "identity.access.changed", "org_id": str(kasha.id),
                   "data": {"email": "cfo@kasha.rw", "name": "Chantal CFO", "role": "admin", "applications": ["finance"], "managed": []}})
    events.handle({"id": str(uuid.uuid4()), "kind": "identity.access.changed", "org_id": str(kasha.id),
                   "data": {"email": "boss@kasha.rw", "name": "Bosco Boss", "role": None, "applications": [], "managed": []}})
    owner.post("/api/approval-rules", json={"kind": "bill", "steps": [{"role": "admin"}]})
    vendor = customer(owner, "Cimerwa", kind="vendor")
    bill = clerk.post("/api/bills", json={"contact_id": vendor["id"], "date": D3, "lines": [{"description": "Paper", "unit_price": 50_000}]}).json()
    outbox.clear()
    assert clerk.post(f"/api/bills/{bill['id']}/approve").status_code == 202
    assert sorted(m["To"] for m in outbox) == ["aline@example.rw", "cfo@kasha.rw"]
    assert all("To approve: Bill" in m["Subject"] for m in outbox)
    assert owner.get("/api/approvals/count").json() == {"mine": 1, "waiting": 1}
    assert clerk.get("/api/approvals/count").json() == {"mine": 0, "waiting": 1}  # who asked never approves
