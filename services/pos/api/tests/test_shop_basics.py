"""Returns and refunds, business details on receipts, product import, stock alerts."""

import uuid

from .conftest import client_for
from .test_sales import new_id, on_hand, sell, till  # noqa: F401  (till is a fixture)


def test_a_cashier_return_waits_for_a_manager(kasha, till):
    c = till["c"]
    sale = sell(till, (till["soda"], 4), payments=[{"method": "cash", "amount": 4000}]).json()
    line = sale["lines"][0]
    cashier = client_for(kasha, role="member")

    body = {"id": new_id(), "sale_id": sale["id"], "reason": "Customer changed mind",
            "lines": [{"sale_line_id": c.get(f"/api/sales/{sale['id']}/returnable").json()[0]["sale_line_id"], "quantity": 1}]}
    asked = cashier.post("/api/returns", json=body)
    assert asked.status_code == 201, asked.text
    cn = asked.json()
    assert cn["status"] == "pending" and cn["number"] == "CN-000001" and cn["total"] == 1000
    assert on_hand(till, till["soda"])["quantity"] == "20"  # nothing back until approved

    # Nobody approves their own; a second return of the same goods is limited by what was sold.
    assert cashier.post(f"/api/returns/{cn['id']}/approve", json={}).json()["detail"]["code"] == "managers_only"
    too_many = cashier.post("/api/returns", json={**body, "id": new_id(),
                                                   "lines": [{**body["lines"][0], "quantity": 4}]})
    assert too_many.json()["detail"]["code"] == "more_than_sold"

    approved = c.post(f"/api/returns/{cn['id']}/approve", json={"note": "ok"}).json()
    assert approved["status"] == "approved" and approved["decided_by"] == "Aline Uwase"
    assert on_hand(till, till["soda"])["quantity"] == "21"
    shift = c.get("/api/shifts/current", params={"branch_id": till["branch"]}).json()
    assert shift["cash_refunds"] == 1000 and shift["expected_cash"] == 10000 + 4000 - 1000
    receipt = c.get(f"/api/sales/{sale['id']}").json()
    assert receipt["returns"][0]["number"] == "CN-000001" and line["total"] == 4000

    daily = c.get("/api/reports/daily").json()["totals"]
    assert daily["total"] == 4000 and daily["refunds"] == 1000 and daily["net"] == 4000 - 1000 - (610 - 153)
    pay = {r["method"]: r for r in c.get("/api/reports/payments").json()["rows"]}
    assert pay["cash"]["refunds"] == 1000 and pay["cash"]["net"] == 3000
    product = c.get("/api/reports/products").json()["rows"][0]
    assert product["quantity"] == "3" and product["sales"] == 3000


def test_a_manager_return_is_approved_at_once_and_damaged_goods_stay_out(till):
    c = till["c"]
    sale = sell(till, (till["soda"], 2)).json()
    rl = c.get(f"/api/sales/{sale['id']}/returnable").json()[0]["sale_line_id"]
    cn = c.post("/api/returns", json={"id": new_id(), "sale_id": sale["id"], "reason": "Broken bottle",
                                      "restock": False, "refund_method": "momo", "refund_reference": "MP77",
                                      "lines": [{"sale_line_id": rl, "quantity": 1}]}).json()
    assert cn["status"] == "approved" and cn["refund_method"] == "momo"
    assert on_hand(till, till["soda"])["quantity"] == "22"  # not put back


def test_business_details_on_receipts_and_no_vat_when_not_registered(till):
    c = till["c"]
    assert c.put("/api/business", json={"tin": "12345"}).json()["detail"]["code"] == "tin_format"
    saved = c.put("/api/business", json={"tin": "101 234 567", "address": "KN 3 Rd, Kigali", "phone": "0788000000",
                                         "receipt_footer": "Goods sold are not returnable after 7 days",
                                         "vat_registered": True}).json()
    assert saved["tin"] == "101234567"
    sale = sell(till, (till["soda"], 1)).json()
    receipt = c.get(f"/api/sales/{sale['id']}").json()
    assert receipt["business"]["tin"] == "101234567" and receipt["business"]["receipt_footer"].startswith("Goods")
    assert receipt["vat"] == 153
    c.put("/api/business", json={"tin": "101234567", "vat_registered": False})
    assert sell(till, (till["soda"], 1)).json()["vat"] == 0


CSV = (
    "sku,name,price,barcode,category,unit,vat_class,price_includes_vat,needs_prescription,tracks_lots,reorder_level\n"
    "SODA,Soda 50 cl (new name),1100,,Drinks,bottle,B,yes,no,no,10\n"
    "WATER-1L,Water 1 L,600,6009999000011,Drinks,bottle,B,yes,no,no,12\n"
    "PARA,Paracetamol 500 mg,1500,,Pain relief,box,A,yes,no,yes,5\n"
)


def test_import_products_from_csv(till):
    c = till["c"]
    bad = c.post("/api/products/import", content=CSV.replace("1500", "-3").encode(),
                 headers={"Content-Type": "text/csv"})
    assert bad.json()["errors"] == [{"row": 4, "field": "price", "code": "invalid"}] and bad.json()["saved"] is False

    preview = c.post("/api/products/import", content=CSV.encode(), headers={"Content-Type": "text/csv"}).json()
    assert preview["saved"] is False and preview["would_create"] == 2 and preview["would_update"] == 1
    done = c.post("/api/products/import?dry_run=false", content=CSV.encode(), headers={"Content-Type": "text/csv"}).json()
    assert done == {"saved": True, "rows": 3, "created": 2, "updated": 1, "errors": []}
    products = {p["sku"]: p for p in c.get("/api/products").json()}
    assert products["SODA"]["name"] == "Soda 50 cl (new name)" and products["SODA"]["price"] == 1100
    assert products["PARA"]["category"] == "Pain relief" and products["PARA"]["tracks_lots"] is True
    # Excel in French saves with semicolons.
    semi = "sku;name;price\nGUM;Chewing gum;100\n"
    assert c.post("/api/products/import?dry_run=false", content=semi.encode(),
                  headers={"Content-Type": "text/csv"}).json()["created"] == 1
    assert "sku,name,price" in c.get("/api/products/import/template").text


def test_low_stock_and_expiry_alerts(till):
    c = till["c"]
    soda = c.get(f"/api/products/{till['soda']}").json()
    c.patch(f"/api/products/{till['soda']}", json={**{k: soda[k] for k in (
        "sku", "name", "barcode", "category_id", "unit", "price", "price_includes_vat", "vat_class",
        "needs_prescription", "tracks_lots", "is_active")}, "reorder_level": 30})
    found = c.get("/api/stock/alerts", params={"branch_id": till["branch"], "days": 120}).json()
    assert [(l["sku"], l["quantity"]) for l in found["low"]] == [("SODA", "24")]
    near = c.get("/api/stock/alerts", params={"branch_id": till["branch"], "days": 365}).json()["expiring"]
    assert [b["batch"] for b in near] in (["SOON"], [])  # depends on today's date vs 31/01/2027


def test_a_cash_refund_comes_out_of_the_cashiers_till(kasha, till):
    """The approver does not need a till of their own: the cashier who asked hands the money over."""
    c = till["c"]
    cashier = client_for(kasha, role="member")
    assert cashier.post("/api/shifts/open", json={"branch_id": till["branch"], "opening_float": 5000}).status_code in (200, 201)
    sale = sell({**till, "c": cashier}, (till["soda"], 2), payments=[{"method": "cash", "amount": 2000}]).json()
    line = cashier.get(f"/api/sales/{sale['id']}/returnable").json()[0]["sale_line_id"]
    cn = cashier.post("/api/returns", json={"id": new_id(), "sale_id": sale["id"], "reason": "Wrong drink",
                                            "lines": [{"sale_line_id": line, "quantity": 1}]}).json()
    # The owner closes their own till first: approving still works.
    own = c.get("/api/shifts/current", params={"branch_id": till["branch"]}).json()
    c.post(f"/api/shifts/{own['id']}/close", json={"counted_cash": own["expected_cash"]})
    approved = c.post(f"/api/returns/{cn['id']}/approve", json={"note": "ok"})
    assert approved.status_code == 200, approved.text
    mine = cashier.get("/api/shifts/current", params={"branch_id": till["branch"]}).json()
    assert mine["cash_refunds"] == 1000 and mine["expected_cash"] == 5000 + 2000 - 1000

    # No till open at the branch at all: refused, with a clear reason.
    cashier.post(f"/api/shifts/{mine['id']}/close", json={"counted_cash": mine["expected_cash"]})
    cn2 = cashier.post("/api/returns", json={"id": new_id(), "sale_id": sale["id"], "reason": "Second one",
                                             "lines": [{"sale_line_id": line, "quantity": 1}]}).json()
    assert c.post(f"/api/returns/{cn2['id']}/approve", json={}).json()["detail"]["code"] == "no_open_shift_here"
