"""Stock at average cost; purchase orders received and billed; quotes made into sales orders and invoices; counts;
voids put stock back; and the Stock account always equals the value of the products. Every number is checked."""

from datetime import date, timedelta

from .conftest import client_for
from .test_finance import acc, customer

TODAY = date.today()
D1 = (TODAY - timedelta(days=10)).isoformat()
D2 = (TODAY - timedelta(days=5)).isoformat()
D3 = TODAY.isoformat()


def bal(c, key):
    return next(a for a in c.get("/api/accounts").json() if a["key"] == key)["balance"]


def setup(c):
    vendor = customer(c, "Cimerwa", kind="vendor")
    buyer = customer(c, "Kigali Builders")
    cement = c.post("/api/items", json={"name": "Cement 50 kg", "kind": "product", "purchase_price": 10_000, "sale_price": 15_000,
                                        "track_stock": True, "sku": "CEM-50", "reorder_level": 20}).json()
    assert cement["track_stock"] and cement["on_hand"] == 0
    return vendor, buyer, cement


def stock_of(c, item_id):
    return next(i for i in c.get("/api/stock").json()["items"] if i["id"] == item_id)


def test_buy_receive_bill_sell_and_count(kasha):
    c = client_for(kasha)
    vendor, buyer, cement = setup(c)

    # A purchase order for 100 bags: nothing in the books until goods come in.
    po = c.post("/api/orders", json={"kind": "purchase_order", "contact_id": vendor["id"], "date": D1,
                                     "lines": [{"item_id": cement["id"], "quantity": 100}]}).json()
    assert (po["status"], po["total"], po["lines"][0]["unit_price"]) == ("draft", 1_000_000, 10_000)
    assert c.post(f"/api/orders/{po['id']}/receive", json={"date": D1, "lines": [{"line_id": po["lines"][0]["id"], "quantity": 1}]}).json()["detail"]["code"] == "not_open"
    po = c.post(f"/api/orders/{po['id']}/status", json={"status": "open"}).json()
    assert po["status"] == "open"

    line = po["lines"][0]["id"]
    too_many = c.post(f"/api/orders/{po['id']}/receive", json={"date": D1, "lines": [{"line_id": line, "quantity": 101}]})
    assert too_many.json()["detail"]["code"] == "more_than_ordered"
    po = c.post(f"/api/orders/{po['id']}/receive", json={"date": D1, "lines": [{"line_id": line, "quantity": 60}]}).json()
    assert po["status"] == "partial" and po["lines"][0]["received"] == 60
    assert stock_of(c, cement["id"])["on_hand"] == 60 and stock_of(c, cement["id"])["value"] == 600_000
    assert bal(c, "stock") == 600_000 and bal(c, "grni") == 600_000

    # The bill for what came in, at a higher price than ordered: the difference goes to stock.
    made = c.post(f"/api/orders/{po['id']}/convert", json={"to": "bill", "date": D2}).json()
    bill = c.get(f"/api/bills/{made['id']}").json()
    assert bill["status"] == "draft" and bill["lines"][0]["quantity"] == 60 and bill["lines"][0]["order_line_id"] == line
    edited = c.put(f"/api/bills/{bill['id']}", json={"contact_id": vendor["id"], "date": D2, "reference": "CIM-881", "lines": [
        {**{k: bill["lines"][0][k] for k in ("item_id", "description", "quantity", "order_line_id")}, "unit_price": 10_500}]}).json()
    assert edited["total"] == 630_000
    assert c.post(f"/api/bills/{bill['id']}/approve").json()["status"] == "open"
    assert bal(c, "payable") == 630_000 and bal(c, "grni") == 0 and bal(c, "stock") == 630_000
    assert stock_of(c, cement["id"])["value"] == 630_000

    po = c.post(f"/api/orders/{po['id']}/receive", json={"date": D2, "lines": [{"line_id": line, "quantity": 40}]}).json()
    assert po["status"] == "received"
    s = stock_of(c, cement["id"])
    assert (s["on_hand"], s["value"], s["avg_cost"]) == (100, 1_030_000, 10_300)

    # A quote, accepted, made into a sales order, then an invoice: the cost of the bags sold, at average cost.
    quote = c.post("/api/orders", json={"kind": "quote", "contact_id": buyer["id"], "date": D3, "due_date": D3,
                                        "lines": [{"item_id": cement["id"], "quantity": 30}]}).json()
    assert quote["total"] == 450_000
    assert c.post(f"/api/orders/{quote['id']}/status", json={"status": "sent"}).json()["status"] == "sent"
    assert c.get(f"/api/orders/{quote['id']}/pdf").headers["content-type"] == "application/pdf"
    so = c.post(f"/api/orders/{quote['id']}/convert", json={"to": "sales_order"}).json()
    assert c.get(f"/api/orders/{quote['id']}").json()["status"] == "done"
    inv_ref = c.post(f"/api/orders/{so['id']}/convert", json={"to": "invoice"}).json()
    inv = c.post(f"/api/invoices/{inv_ref['id']}/approve").json()
    assert inv["status"] == "open" and inv["total"] == 450_000
    assert bal(c, "cogs") == 309_000 and bal(c, "stock") == 721_000
    assert c.get(f"/api/orders/{so['id']}").json()["status"] == "done"
    s = stock_of(c, cement["id"])
    assert (s["on_hand"], s["value"]) == (70, 721_000)

    # Voided: the bags come back at what they cost.
    c.post(f"/api/invoices/{inv['id']}/void", json={"reason": "Wrong customer"})
    assert stock_of(c, cement["id"])["on_hand"] == 100 and bal(c, "stock") == 1_030_000 and bal(c, "cogs") == 0
    assert c.get(f"/api/orders/{so['id']}").json()["status"] == "open"

    # Not more than there is.
    big = c.post("/api/invoices", json={"contact_id": buyer["id"], "date": D3, "lines": [{"item_id": cement["id"], "quantity": 200}]}).json()
    refused = c.post(f"/api/invoices/{big['id']}/approve").json()
    assert refused["detail"]["code"] == "not_enough_stock"

    # A count finds 98: two bags out at average cost, to stock adjustments.
    counted = c.post("/api/stock/adjust", json={"item_id": cement["id"], "date": D3, "counted": 98, "reason": "Two bags torn"}).json()
    assert counted["on_hand"] == 98 and counted["value"] == 1_009_400
    assert bal(c, "stock_adjust") == 20_600

    # Bought on a bill without an order: straight into stock.
    direct = c.post("/api/bills", json={"contact_id": vendor["id"], "date": D3, "lines": [{"item_id": cement["id"], "quantity": 10, "unit_price": 11_000}]},
                    params={"approve": True}).json()
    assert direct["status"] == "open"
    listing = c.get("/api/stock").json()
    assert listing["total"] == listing["books"] == 1_119_400 and stock_of(c, cement["id"])["on_hand"] == 108
    moves = c.get(f"/api/stock/{cement['id']}/moves").json()["moves"]
    assert {m["kind"] for m in moves} >= {"receipt", "bill", "sale", "undo", "adjust"}
    tb = c.get("/api/reports/trial-balance").json()
    assert tb["debit"] == tb["credit"]


def test_opening_stock_and_rules(kasha):
    c = client_for(kasha)
    vendor, buyer, cement = setup(c)
    opened = c.post("/api/stock/adjust", json={"item_id": cement["id"], "date": D1, "counted": 50, "unit_cost": 9_000, "opening": True,
                                               "reason": "Stock before Nezal"}).json()
    assert (opened["on_hand"], opened["value"]) == (50, 450_000)
    assert bal(c, "opening") == 450_000
    assert c.put(f"/api/items/{cement['id']}", json={"name": "Cement 50 kg", "kind": "product", "track_stock": False}).json()["detail"]["code"] == "stock_not_empty"
    # A quote cannot be received; a sales order cannot become a bill.
    quote = c.post("/api/orders", json={"kind": "quote", "contact_id": buyer["id"], "date": D1, "lines": [{"description": "Delivery", "unit_price": 20_000}]}).json()
    assert c.post(f"/api/orders/{quote['id']}/convert", json={"to": "bill"}).json()["detail"]["code"] == "status_not_allowed"
    assert c.post("/api/orders", json={"kind": "purchase_order", "contact_id": buyer["id"], "date": D1,
                                       "lines": [{"description": "x", "unit_price": 1}]}).status_code == 422  # a customer is not a vendor
    listing = c.get("/api/orders", params={"kind": "quote"}).json()
    assert [o["number"] for o in listing["orders"]] == [1]


def test_approvals_for_bills_payments_and_expenses(kasha):
    owner = client_for(kasha)
    vendor = customer(owner, "Cimerwa", kind="vendor")
    clerk = client_for(kasha, role="member", email="clerk@kasha.rw", name="Claire Clerk", app_role="manager")
    boss = client_for(kasha, role="admin", email="boss@kasha.rw", name="Bosco Boss")
    ceo = client_for(kasha, role="member", email="ceo@kasha.rw", name="Celine CEO", app_role="manager")
    assert clerk.post("/api/approval-rules", json={"kind": "bill", "steps": [{"role": "owner"}]}).json()["detail"]["code"] == "owners_only"
    rule = owner.post("/api/approval-rules", json={"kind": "bill", "min_amount": 1_000_000,
                                                   "steps": [{"role": "admin"}, {"email": "CEO@kasha.rw", "name": "The CEO"}]}).json()
    assert rule["names"] == ["An owner or administrator", "The CEO"]

    small = clerk.post("/api/bills", json={"contact_id": vendor["id"], "date": D1, "lines": [{"description": "Paper", "unit_price": 500_000}]}).json()
    assert clerk.post(f"/api/bills/{small['id']}/approve").json()["status"] == "open"  # under the amount: no approval

    big = clerk.post("/api/bills", json={"contact_id": vendor["id"], "date": D1, "lines": [{"description": "Laptops", "unit_price": 2_000_000}]}).json()
    asked = clerk.post(f"/api/bills/{big['id']}/approve")
    assert asked.status_code == 202 and asked.json()["approval"]["waiting_for"] == "An owner or administrator"
    assert clerk.get(f"/api/bills/{big['id']}").json()["status"] == "draft"
    assert clerk.post(f"/api/bills/{big['id']}/approve").json()["detail"]["code"] == "approve_other_person"
    mine = boss.get("/api/approvals").json()
    assert len(mine) == 1 and mine[0]["can_approve"]
    assert ceo.get("/api/approvals").json() == []  # not the CEO's step yet
    step = boss.post(f"/api/approvals/{mine[0]['id']}/approve").json()
    assert step["approval"]["waiting_for"] == "The CEO"
    assert boss.post(f"/api/approvals/{mine[0]['id']}/approve").json()["detail"]["code"] == "not_your_step"
    done = ceo.post(f"/api/approvals/{mine[0]['id']}/approve").json()
    assert done["result"]["status"] == "open" and bal(owner, "payable") == 2_500_000
    assert [h["by"] for h in owner.get(f"/api/bills/{big['id']}").json()["approval"]["history"]] == ["Bosco Boss", "Celine CEO"]

    # Paying a bill from 100,000 up: the owner approves, then it is paid.
    owner.post("/api/approval-rules", json={"kind": "bill_payment", "min_amount": 100_000, "steps": [{"role": "owner"}]})
    bank = acc(owner, "1000")
    wait = clerk.post(f"/api/bills/{big['id']}/payments", json={"date": D2, "amount": 150_000, "account_id": bank["id"]})
    assert wait.status_code == 202 and owner.get(f"/api/bills/{big['id']}").json()["paid"] == 0
    paid = owner.post(f"/api/approvals/{wait.json()['approval']['id']}/approve").json()
    assert paid["result"]["paid"] == 150_000 and bal(owner, "bank") == -150_000

    # An expense sent back, asked again, approved.
    owner.post("/api/approval-rules", json={"kind": "expense", "min_amount": 0, "steps": [{"role": "owner"}]})
    office = acc(owner, "6400")
    expense = {"date": D2, "paid_from": bank["id"], "payee": "Simba", "lines": [{"account_id": office["id"], "description": "Toner", "amount": 40_000}]}
    first = clerk.post("/api/expenses", json=expense).json()["approval"]
    back = owner.post(f"/api/approvals/{first['id']}/send-back", json={"reason": "Use the supplier on contract"}).json()
    assert back["status"] == "sent_back" and back["history"][-1]["reason"] == "Use the supplier on contract"
    second = clerk.post("/api/expenses", json=expense).json()["approval"]
    made = owner.post(f"/api/approvals/{second['id']}/approve").json()
    assert made["result"]["total"] == 40_000 and acc(owner, "6400")["balance"] == 40_000
    tb = owner.get("/api/reports/trial-balance").json()
    assert tb["debit"] == tb["credit"]
