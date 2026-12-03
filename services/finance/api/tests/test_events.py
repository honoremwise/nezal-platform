"""Money from the other Nezal applications, booked by itself: payroll from HR, payment requests from Service Desk,
POS takings and Campus fees. Each event is booked once, balanced, and only for businesses that use Nezal Finance."""

import uuid
from datetime import date, timedelta

from app import events

from .conftest import client_for

TODAY = date.today()
D = (TODAY - timedelta(days=5)).isoformat()


def send(business, kind: str, /, **data) -> bool:
    return events.handle({"id": str(uuid.uuid4()), "kind": kind, "org_id": str(business.id), "at": f"{D}T10:00:00+00:00",
                          "data": {k: str(v) if isinstance(v, uuid.UUID) else v for k, v in data.items()}})


def bal(c, key=None, name=None):
    a = next(a for a in c.get("/api/accounts").json() if (key and a["key"] == key) or (name and a["name"] == name))
    return a["balance"]


def test_payroll_approved_then_paid(kasha):
    c = client_for(kasha)
    run = uuid.uuid4()
    payroll = dict(run_id=run, group="Monthly", period_start="2026-11-01", period_end=D, currency="RWF", people=3,
                   gross=1_500_000, employer=120_000, tax=250_000, social=210_000, other=50_000, net=1_110_000)
    assert send(kasha, "hr.payroll.approved", **payroll)
    assert bal(c, "salaries") == 1_500_000 and bal(c, "paye") == 250_000 and bal(c, "rssb") == 210_000 and bal(c, "net_pay") == 1_110_000
    assert bal(c, "payroll_other") == 50_000
    assert send(kasha, "hr.payroll.approved", **payroll)  # the same payroll again (another event id): booked once
    assert bal(c, "salaries") == 1_500_000
    assert send(kasha, "hr.payroll.paid", **payroll, paid_at=f"{TODAY}T09:00:00+00:00")
    assert bal(c, "net_pay") == 0 and bal(c, "bank") == -1_110_000
    assert {j["source"] for j in c.get("/api/journals").json()} == {"payroll"}
    tb = c.get("/api/reports/trial-balance").json()
    assert tb["debit"] == tb["credit"]


def test_desk_payment_is_an_expense_from_its_account(kasha):
    c = client_for(kasha)
    send(kasha, "desk.payment.paid", ticket_id=uuid.uuid4(), number=12, subject="Toner", payee="Kigali Office Supplies",
         pay_to="BK 0004", account="Petty cash", total=64_000, currency="RWF", paid_on=D, method="cash", reference="R-1",
         kind="Paying someone", lines=[{"description": "Toner", "amount": 50_000}, {"description": "Paper", "amount": 14_000}])
    assert bal(c, "other_expense") == 64_000 and bal(c, "cash") == -64_000  # no account of that name: the cash account (paid in cash)
    vendor = next(x for x in c.get("/api/contacts", params={"kind": "vendor"}).json() if x["name"] == "Kigali Office Supplies")
    assert vendor["kind"] == "vendor"
    j = c.get("/api/journals", params={"source": "desk"}).json()[0]
    assert [x["description"] for x in j["lines"]][:2] == ["Toner", "Paper"] and "#12" in j["memo"]


def test_pos_takings_and_campus_fees(kasha):
    c = client_for(kasha)
    send(kasha, "pos.shift.closed", shift_id=uuid.uuid4(), name="Fabrice", branch="Kimironko", closed_at=f"{D}T18:00:00+00:00",
         money={"sales": 12, "total": 118_000, "vat": 18_000, "cash": 50_000, "momo": 40_000, "card": 20_000, "cost": 60_000,
                "expected_cash": 50_000, "counted_cash": 49_000})
    assert bal(c, "sales") == 100_000 and bal(c, "vat_out") == 18_000 and bal(c, "momo") == 40_000
    assert bal(c, "cash") == 49_000 and bal(c, "receivable") == 8_000 and bal(c, "cogs") == 60_000 and bal(c, "cash_over_short") == 1_000
    invoice = uuid.uuid4()
    send(kasha, "campus.fee.invoiced", invoice_id=invoice, number="INV-2026-00001", total=900_000, student="Belyse Ingabire", reg_number="KUT/1")
    send(kasha, "campus.fee.adjusted", adjustment_id=uuid.uuid4(), kind="scholarship", amount=100_000, reason="Merit", student="Belyse Ingabire")
    send(kasha, "campus.fee.paid", payment_id=uuid.uuid4(), amount=300_000, method="mobile_money", paid_on=D, receipt="R-9", student="Belyse Ingabire")
    assert bal(c, "tuition") == 900_000 and bal(c, "scholarships") == 100_000 and bal(c, "receivable") == 8_000 + 500_000
    send(kasha, "campus.fee.cancelled", invoice_id=invoice, number="INV-2026-00001")
    assert bal(c, "tuition") == 0
    bs = c.get("/api/reports/balance-sheet").json()
    assert bs["balanced"]


def test_a_business_without_finance_is_left_alone(kasha, simba):
    client_for(kasha)
    assert send(simba, "desk.payment.paid", ticket_id=uuid.uuid4(), number=1, subject="x", payee="y", account=None, total=10,
                currency="RWF", paid_on=D, method="bank", reference=None, lines=[])


def test_the_company_profile_comes_from_the_nezal_account(kasha):
    c = client_for(kasha)
    send(kasha, "identity.company.changed", slug=kasha.slug, name="Kasha Ltd", tin="109876543", address="KN 3 Rd, Kigali",
         phone="+250 788 111 222", email="hello@kasha.rw", payment_details="BK 00040-555 · MoMo 123456", apps=["finance"])
    company = c.get("/api/me").json()["company"]
    assert company["name"] == "Kasha Ltd" and company["tin"] == "109876543" and company["invoice_note"].startswith("BK 00040")


def test_nezal_books_its_subscriptions(kasha):  # kasha plays Nezal's own company here
    c = client_for(kasha)
    sub = uuid.uuid4()
    bill = dict(invoice_id=sub, number="NZ-2026-0042", client="Umucyo Pharmacy", client_slug="umucyo", client_tin="100200300",
                client_email="info@umucyo.rw", client_address="Kigali", currency="RWF", total=50_000,
                issued_at=f"{D}T08:00:00+00:00", due_at=f"{TODAY}T21:59:59+00:00", paid_at=None, reference=None,
                lines=[{"description": "Nezal POS, November", "amount": 50_000}])
    send(kasha, "identity.invoice.issued", **bill)
    send(kasha, "identity.invoice.issued", **bill)  # told twice: one invoice
    invoices = c.get("/api/invoices").json()["documents"]
    mine = [i for i in invoices if i["reference"] == "NZ-2026-0042"]
    assert len(mine) == 1 and mine[0]["status"] == "open" and mine[0]["total"] == 50_000
    assert bal(c, "subscriptions") == 50_000 and bal(c, "receivable") == 50_000
    send(kasha, "identity.invoice.paid", **{**bill, "paid_at": f"{TODAY}T09:00:00+00:00", "reference": "BK-77"})
    assert bal(c, "receivable") == 0 and bal(c, "bank") == 50_000
    paid = next(i for i in c.get("/api/invoices").json()["documents"] if i["reference"] == "NZ-2026-0042")
    assert paid["status"] == "paid"
    tb = c.get("/api/reports/trial-balance").json()
    assert tb["debit"] == tb["credit"]


def test_a_cancelled_subscription_invoice_is_voided(kasha):
    c = client_for(kasha)
    sub = uuid.uuid4()
    bill = dict(invoice_id=sub, number="NZ-2026-0043", client="Simba Stores", currency="RWF", total=20_000,
                issued_at=f"{D}T08:00:00+00:00", due_at=None, lines=[{"description": "Nezal HR", "amount": 20_000}])
    send(kasha, "identity.invoice.issued", **bill)
    send(kasha, "identity.invoice.voided", **bill)
    assert bal(c, "subscriptions") == 0 and bal(c, "receivable") == 0
    assert next(i for i in c.get("/api/invoices").json()["documents"] if i["reference"] == "NZ-2026-0043")["status"] == "void"


def test_vendors_customers_and_items_come_from_the_other_applications(kasha):
    c = client_for(kasha)
    supplier, customer, product = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    send(kasha, "desk.supplier.changed", supplier_id=supplier, name="Kigali Office Supplies", tin="101", phone=None, email=None,
         pay_to="Bank of Kigali 0004", active=True)
    send(kasha, "desk.supplier.changed", supplier_id=supplier, name="Kigali Office Supplies Ltd", tin="101", phone=None,
         email="sales@kos.rw", pay_to="Bank of Kigali 0004", active=True)  # renamed there: the same vendor here
    vendors = [x for x in c.get("/api/contacts", params={"kind": "vendor"}).json() if "Kigali Office" in x["name"]]
    assert len(vendors) == 1 and vendors[0]["name"] == "Kigali Office Supplies Ltd" and vendors[0]["email"] == "sales@kos.rw"
    send(kasha, "pos.customer.changed", customer_id=customer, name="Hotel des Mille Collines", phone="+250 788 1", tin="102",
         address="Kigali", active=True)
    assert any(x["name"] == "Hotel des Mille Collines" for x in c.get("/api/contacts", params={"kind": "customer"}).json())
    send(kasha, "pos.product.changed", product_id=product, name="Rwanda tea 500 g", sku="TEA-500", unit="pack", price=2000, vat=18,
         active=True)
    send(kasha, "pos.product.changed", product_id=product, name="Rwanda tea 500 g", sku="TEA-500", unit="pack", price=2100, vat=18,
         active=True)
    tea = [x for x in c.get("/api/items").json() if x["name"] == "Rwanda tea 500 g"]
    assert len(tea) == 1 and tea[0]["sale_price"] == 2100 and tea[0]["tax_rate_id"]


def test_company_details_changed_here_go_to_the_nezal_account(kasha):
    from sqlalchemy import select

    from app.db import tenant_session
    from app.models import OutboxEvent

    owner = client_for(kasha)
    saved = owner.put("/api/company", json={"tin": "107777777", "phone": "+250 788 7", "vat_registered": True})
    assert saved.status_code == 200, saved.text
    with tenant_session(kasha.id) as db:
        sent = [e.payload for e in db.scalars(select(OutboxEvent).where(OutboxEvent.kind == "finance.company.changed"))]
    assert sent[-1]["tin"] == "107777777" and sent[-1]["by"] and "fiscal_start_month" not in sent[-1]
    manager = client_for(kasha, role="member", app_role="manager", email="books@kasha.rw")
    refused = manager.put("/api/company", json={"tin": "100000000", "phone": "+250 788 7", "vat_registered": True})
    assert refused.json()["detail"]["code"] == "company_owners_only"


def test_spending_budgets_come_from_service_desk_and_go_back(kasha):
    from sqlalchemy import select

    from app.db import tenant_session
    from app.models import OutboxEvent

    c = client_for(kasha)
    fund = uuid.uuid4()
    send(kasha, "desk.fund.changed", fund_id=fund, name="Petty cash", number=None, currency="RWF", budget=600_000,
         year=TODAY.year, spent=150_000, committed=50_000, active=True)
    rows = c.get("/api/reports/fund-budgets").json()
    petty = next(r for r in rows if r["name"] == "Petty cash")
    assert (petty["budget"], petty["spent"], petty["committed"], petty["left"]) == (600_000, 150_000, 50_000, 400_000)
    saved = c.put(f"/api/reports/fund-budgets/{petty['id']}", json={"budget": 800_000, "year": TODAY.year}).json()
    assert saved["left"] == 600_000
    with tenant_session(kasha.id) as db:
        back = [e.payload for e in db.scalars(select(OutboxEvent).where(OutboxEvent.kind == "finance.fund_budget.changed"))]
    assert back[-1]["fund_id"] == str(fund) and back[-1]["budget"] == 800_000
    send(kasha, "desk.fund.changed", fund_id=fund, name="Petty cash", removed=True)
    assert all(r["name"] != "Petty cash" for r in c.get("/api/reports/fund-budgets").json())


def test_the_bookkeeper_chooses_the_account_of_a_source_of_funds(kasha):
    c = client_for(kasha)
    fund = uuid.uuid4()
    # An older payment, booked before journals remembered their source, on an account made by name for it.
    from app.db import tenant_session
    from app.models import Account

    with tenant_session(kasha.id) as db:
        db.add(Account(org_id=kasha.id, code="1090", name="Main account", type="asset", detail="bank", is_active=True))
        db.commit()
    send(kasha, "desk.payment.paid", ticket_id=uuid.uuid4(), number=1, subject="Paper", payee="Kigali Office Supplies",
         pay_to=None, account="Main account", total=30_000, currency="RWF", paid_on=D, method="bank", reference="R-1", lines=[])
    send(kasha, "desk.fund.changed", fund_id=fund, name="Main account", number=None, currency="RWF", budget=None, year=None,
         spent=30_000, committed=0, active=True)
    send(kasha, "desk.payment.paid", ticket_id=uuid.uuid4(), number=2, subject="Toner", payee="Kigali Office Supplies",
         pay_to=None, account="Main account", fund_id=fund, total=20_000, currency="RWF", paid_on=D, method="bank",
         reference="R-2", lines=[])
    assert bal(c, name="Main account") == -50_000
    row = next(r for r in c.get("/api/reports/fund-budgets").json() if r["name"] == "Main account")
    assert row["account"] == "1090 Main account"  # guessed by its name
    bank = next(a for a in c.get("/api/accounts").json() if a["key"] == "bank")
    saved = c.put(f"/api/reports/fund-budgets/{row['id']}", json={"budget": None, "year": None, "account_id": bank["id"]}).json()
    assert saved["moved"] == 2 and saved["kept"] == 0 and saved["account"].endswith(bank["name"])
    assert bal(c, "bank") == -50_000
    assert not next(a for a in c.get("/api/accounts").json() if a["name"] == "Main account")["is_active"]  # empty now
    send(kasha, "desk.payment.paid", ticket_id=uuid.uuid4(), number=3, subject="Ink", payee="Kigali Office Supplies",
         pay_to=None, account="Main account", fund_id=fund, total=5_000, currency="RWF", paid_on=D, method="bank",
         reference="R-3", lines=[])
    assert bal(c, "bank") == -55_000  # new payments go to the chosen account
    tb = c.get("/api/reports/trial-balance").json()
    assert tb["debit"] == tb["credit"]
