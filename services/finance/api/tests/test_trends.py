"""Financial trends, with every number checked: profit and loss by month, margins, cash and how long it lasts, the same
month last year, where income and costs come from, customers and suppliers, days to get paid, and the Excel workbook."""

import calendar
import io
import uuid
from datetime import date

from .conftest import client_for
from .test_events import send
from .test_finance import acc, customer

TODAY = date.today()


def month(back: int, day: int = 1) -> date:
    k = TODAY.year * 12 + TODAY.month - 1 - back
    return date(k // 12, k % 12 + 1, day)


def journal(c, day: date, memo: str, debit: dict, credit: dict, amount: int):
    made = c.post("/api/journals", json={"date": day.isoformat(), "memo": memo, "lines": [
        {"account_id": debit["id"], "debit": amount}, {"account_id": credit["id"], "credit": amount}]})
    assert made.status_code in (200, 201), made.text


def books(kasha):
    """Capital 14 months ago; a sale last year in this month; till takings last month; this month an invoice and a
    payment request paid in cash."""
    c = client_for(kasha)
    bank, sales, capital = acc(c, "1000"), acc(c, "4000"), acc(c, "3000")
    journal(c, month(14, 3), "Capital", bank, capital, 1_000_000)
    journal(c, month(12, 5), "Sale a year ago", bank, sales, 200_000)
    send(kasha, "pos.shift.closed", shift_id=uuid.uuid4(), name="Fabrice", branch="Kimironko",
         closed_at=f"{month(1, 10)}T18:00:00+00:00",
         money={"sales": 3, "total": 118_000, "vat": 18_000, "cash": 118_000, "momo": 0, "card": 0, "cost": 0,
                "expected_cash": 118_000, "counted_cash": 118_000})
    send(kasha, "desk.payment.paid", ticket_id=uuid.uuid4(), number=7, subject="Toner", payee="Kigali Office Supplies",
         pay_to=None, account=None, total=50_000, currency="RWF", paid_on=month(0).isoformat(), method="cash", reference="R-7",
         lines=[])
    hotel = customer(c, terms=30)
    draft = c.post("/api/invoices", json={"contact_id": hotel["id"], "date": month(0).isoformat(), "lines": [
        {"description": "Catering", "quantity": 1, "unit_price": 300_000, "account_id": sales["id"]}]}).json()
    assert c.post(f"/api/invoices/{draft['id']}/approve").json()["status"] == "open"
    return c


def test_trends_month_by_month(kasha):
    c = books(kasha)
    t = c.get("/api/reports/trends", params={"months": 12}).json()
    assert len(t["periods"]) == 12 and t["periods"][-1]["key"] == TODAY.strftime("%Y-%m")
    p = t["pnl"]
    assert p["income"][-2:] == [100_000, 300_000] and sum(p["income"]) == 400_000  # the sale a year ago is before the window
    assert p["costs"][-1] == 50_000 and p["net_profit"][-2:] == [100_000, 250_000]
    sales = next(r for r in p["groups"]["income"] if r["code"] == "4000")
    assert sales["total"] == 400_000
    assert t["margins"]["gross"][-1] == 100.0 and t["margins"]["net"][-1] == 83.3 and t["margins"]["net"][0] is None

    cash = t["cash"]
    assert cash["opening"] == 1_200_000 and cash["change"][-2:] == [118_000, -50_000] and cash["balance"][-1] == 1_268_000
    assert cash["monthly_change"] == 22_667 and cash["burn"] == 0 and cash["runway_months"] is None

    this = t["yoy"][-1]
    assert this["month"] == TODAY.strftime("%Y-%m")
    assert (this["this"]["income"], this["last"]["income"], this["change"]["income"]) == (300_000, 200_000, 50.0)

    income = {r["source"]: r["values"] for r in t["sources"]["income"]}
    costs = {r["source"]: r["values"] for r in t["sources"]["costs"]}
    assert income["pos"][-2] == 100_000 and income["sales"][-1] == 300_000 and costs["desk"][-1] == 50_000

    top = t["customers"]["top"][0]
    assert (top["name"], top["total"], top["share"]) == ("Kigali Hotels", 300_000, 75.0)
    assert t["customers"]["without_contact"][-2] == 100_000  # the till's takings have no customer
    assert t["suppliers"]["top"][0]["name"] == "Kigali Office Supplies" and t["suppliers"]["top"][0]["share"] == 100.0
    assert t["days_to_get_paid"][-1] == calendar.monthrange(TODAY.year, TODAY.month)[1]  # nothing paid yet: the whole month


def test_trends_by_quarter_and_burn(kasha):
    c = books(kasha)
    bank, office = acc(c, "1000"), next(a for a in c.get("/api/accounts").json() if a["type"] == "expense" and a["detail"] == "expense")
    journal(c, month(0), "Rent", office, bank, 900_000)
    t = c.get("/api/reports/trends", params={"months": 12, "by": "quarter"}).json()
    assert len(t["periods"]) == 4 and t["pnl"]["income"][-1] == 400_000
    cash = t["cash"]
    assert cash["balance"][-1] == 368_000
    assert cash["monthly_change"] == round((118_000 - 50_000 - 900_000) / 3) and cash["burn"] == 277_333
    assert cash["runway_months"] == round(368_000 / 277_333, 1)


def test_trends_workbook(kasha):
    from openpyxl import load_workbook

    c = books(kasha)
    got = c.get("/api/reports/trends.xlsx", params={"months": 6})
    assert got.status_code == 200 and got.headers["content-type"].startswith("application/vnd.openxmlformats")
    wb = load_workbook(io.BytesIO(got.content))
    assert wb.sheetnames == ["Profit and loss", "Margins", "Cash", "Year on year", "Where it comes from", "Customers", "Suppliers",
                             "Days to get paid"]
    pl = wb["Profit and loss"]
    net = next(row for row in pl.iter_rows(values_only=True) if row[0] == "Net profit")
    assert net[-1] == 350_000  # the total of the six months
