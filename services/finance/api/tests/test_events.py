"""Money from the other Nezal applications, booked by itself: payroll from HR, payment requests from Service Desk,
POS takings and Campus fees. Each event is booked once, balanced, and only for businesses that use Nezal Finance."""

import uuid
from datetime import date, timedelta

from app import events

from .conftest import client_for

TODAY = date.today()
D = (TODAY - timedelta(days=5)).isoformat()


def send(business, kind: str, **data) -> bool:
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
    assert bal(c, "other_expense") == 64_000 and bal(c, name="Petty cash") == -64_000  # an account of that name is made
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
