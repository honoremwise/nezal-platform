"""Invoices and bills in another currency: posted at their date's rate, paid at the payment's rate (the difference is an
exchange gain or loss), revalued at a month's end and reversed the next day. Every number is checked."""

from datetime import date, timedelta

from .conftest import client_for
from .test_finance import acc

TODAY = date.today()
D1, D2, D3 = (TODAY - timedelta(days=20)).isoformat(), (TODAY - timedelta(days=10)).isoformat(), (TODAY - timedelta(days=2)).isoformat()


def key(c, k):
    return next(a for a in c.get("/api/accounts").json() if a["key"] == k)["balance"]


def test_dollars_invoiced_paid_revalued(kasha):
    c = client_for(kasha)
    assert c.post("/api/currencies/rates", json={"currency": "RWF", "day": D1, "rate": 1}).json()["detail"]["code"] == "invalid"
    c.post("/api/currencies/rates", json={"currency": "usd", "day": D1, "rate": 1300})
    c.post("/api/currencies/rates", json={"currency": "USD", "day": D3, "rate": 1350})
    rates = c.get("/api/currencies").json()
    assert rates["base"] == "RWF" and rates["latest"] == [{**rates["latest"][0], "currency": "USD", "rate": 1350.0}]

    hotel = c.post("/api/contacts", json={"kind": "customer", "name": "Marriott Group", "currency": "USD"}).json()
    vendor = c.post("/api/contacts", json={"kind": "vendor", "name": "Dell Dubai", "currency": "USD"}).json()
    assert hotel["currency"] == "USD"
    sales, bank = acc(c, "4000"), acc(c, "1000")

    inv = c.post("/api/invoices", params={"approve": True}, json={"contact_id": hotel["id"], "date": D1,
                 "lines": [{"description": "Conference package", "unit_price": 1000, "account_id": sales["id"]}]}).json()
    assert (inv["currency"], inv["rate"], inv["total"], inv["base_total"]) == ("USD", 1300.0, 1000, 1_300_000)
    assert key(c, "receivable") == 1_300_000 and acc(c, "4000")["balance"] == 1_300_000
    no_rate = c.post("/api/invoices", json={"contact_id": hotel["id"], "date": D1, "currency": "EUR",
                                            "lines": [{"description": "x", "unit_price": 1}]}).json()
    assert no_rate["detail"]["code"] == "no_rate"

    paid = c.post(f"/api/invoices/{inv['id']}/payments", json={"date": D2, "amount": 400, "account_id": bank["id"], "rate": 1320}).json()
    assert paid["paid"] == 400 and paid["payments"][0]["base_amount"] == 528_000
    assert key(c, "receivable") == 780_000 and key(c, "fx") == 8_000  # 400 x (1,320 - 1,300)

    bill = c.post("/api/bills", params={"approve": True}, json={"contact_id": vendor["id"], "date": D1,
                  "lines": [{"description": "Laptops", "unit_price": 500, "account_id": acc(c, "6400")["id"]}]}).json()
    assert bill["base_total"] == 650_000 and key(c, "payable") == 650_000

    # Month-end: what is still open, at 1,350: the invoice is worth 30,000 more, the bill costs 25,000 more.
    reval = c.post("/api/currencies/revalue", json={"day": D3}).json()
    assert len(reval["documents"]) == 2 and reval["total"] == 5_000
    assert c.post("/api/currencies/revalue", json={"day": D3}).json()["detail"]["code"] == "already_revalued"
    opened = {x["currency"]: x for x in c.get("/api/currencies/open").json()}
    assert opened["USD"]["to_receive"] == 600 and opened["USD"]["to_pay"] == 500

    rest = c.post(f"/api/invoices/{inv['id']}/payments", json={"date": D3, "amount": 600, "account_id": bank["id"]}).json()
    assert rest["status"] == "paid" and rest["payments"][-1]["base_amount"] == 810_000
    c.post(f"/api/bills/{bill['id']}/payments", json={"date": D3, "amount": 500, "account_id": bank["id"]})
    assert key(c, "receivable") == 0 and key(c, "payable") == 0
    assert key(c, "bank") == 528_000 + 810_000 - 675_000
    assert key(c, "fx") == 8_000 + 30_000 - 25_000  # realised; the revaluation was reversed the next day
    tb = c.get("/api/reports/trial-balance").json()
    assert tb["debit"] == tb["credit"]


def test_a_payment_undone_in_another_currency(kasha):
    c = client_for(kasha)
    c.post("/api/currencies/rates", json={"currency": "EUR", "day": D1, "rate": 1500})
    client = c.post("/api/contacts", json={"kind": "customer", "name": "GIZ", "currency": "EUR"}).json()
    inv = c.post("/api/invoices", params={"approve": True}, json={"contact_id": client["id"], "date": D1,
                 "lines": [{"description": "Study", "unit_price": 2000}]}).json()
    paid = c.post(f"/api/invoices/{inv['id']}/payments", json={"date": D2, "amount": 2000, "account_id": acc(c, "1000")["id"], "rate": 1490}).json()
    assert paid["status"] == "paid" and key(c, "fx") == -20_000  # a loss: 2,000 x 10
    undone = c.delete(f"/api/invoices/{inv['id']}/payments/{paid['payments'][0]['id']}").json()
    assert undone["status"] == "open" and key(c, "receivable") == 3_000_000 and key(c, "fx") == 0
