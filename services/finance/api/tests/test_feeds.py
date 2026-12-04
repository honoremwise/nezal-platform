"""Statement lines arriving by themselves: pushed lines, MTN MoMo callbacks and statement emails, on a feed's secret
address; kept once; matched with the books; a revoked or wrong address is not found."""

import base64
from datetime import date, timedelta

from fastapi.testclient import TestClient

from app.main import app

from .conftest import client_for
from .test_finance import acc, customer

D = (date.today() - timedelta(days=2)).isoformat()


def outside(business):
    return TestClient(app, base_url=f"http://finance.{business.slug}.localhost")  # no cookie: a bank, MTN, a mail provider


def test_pushed_lines_momo_callbacks_and_emails(kasha, simba):
    c = client_for(kasha)
    momo, bank = acc(c, "1010"), acc(c, "1000")
    clerk = client_for(kasha, role="member", email="clerk@kasha.rw", name="Claire Clerk", app_role="manager")
    assert clerk.post(f"/api/banking/{momo['id']}/feeds", json={"name": "MTN"}).json()["detail"]["code"] == "owners_only"
    feed = c.post(f"/api/banking/{momo['id']}/feeds", json={"name": "MTN MoMo collections"}).json()
    assert feed["url"].endswith(f"/api/feeds/{feed['key']}") and "key" not in c.get(f"/api/banking/{momo['id']}/feeds").json()[0]

    # An invoice paid by MoMo in the books: the callback's line matches it by itself.
    hotel = customer(c)
    inv = c.post("/api/invoices", params={"approve": True}, json={"contact_id": hotel["id"], "date": D,
                 "lines": [{"description": "Lunch", "unit_price": 25_000}]}).json()
    c.post(f"/api/invoices/{inv['id']}/payments", json={"date": date.today().isoformat(), "amount": 25_000, "account_id": momo["id"], "method": "momo"})
    callback = {"financialTransactionId": "8213456", "externalId": "INV-1", "amount": "25000", "currency": "RWF",
                "payer": {"partyIdType": "MSISDN", "partyId": "250788123456"}, "payerMessage": "Lunch", "status": "SUCCESSFUL"}
    got = outside(kasha).post(f"/api/feeds/{feed['key']}", json=callback).json()
    assert got == {"added": 1, "skipped": 0, "matched": 1}
    assert outside(kasha).post(f"/api/feeds/{feed['key']}", json=callback).json()["added"] == 0  # the same callback again
    assert outside(kasha).post(f"/api/feeds/{feed['key']}", json={**callback, "financialTransactionId": "9", "status": "FAILED"}).json()["added"] == 0

    lines = {"lines": [{"date": D, "amount": -1500, "description": "MoMo fee", "reference": "F1"},
                       {"date": D, "amount": 40000, "description": "Deposit", "reference": "D1"}]}
    assert outside(kasha).post(f"/api/feeds/{feed['key']}", json=lines).json()["added"] == 2

    # A statement email for the bank account, passed on by the mail provider.
    mail = c.post(f"/api/banking/{bank['id']}/feeds", json={"name": "BK statements", "kind": "email"}).json()
    csv = f"Date,Description,Amount\n{D},Transfer in,150000\n{D},Bank charges,-2000\n".encode()
    email = {"From": "statements@bk.rw", "Subject": "Your statement", "Attachments": [
        {"Name": "statement.csv", "Content": base64.b64encode(csv).decode(), "ContentType": "text/csv"},
        {"Name": "logo.png", "Content": "", "ContentType": "image/png"}]}
    assert outside(kasha).post(f"/api/feeds/{mail['key']}", json=email).json()["added"] == 2
    assert len(c.get(f"/api/banking/{bank['id']}/lines", params={"status": "all"}).json()) == 2

    # Not found: another company's address, a wrong key, a revoked feed.
    assert outside(simba).post(f"/api/feeds/{feed['key']}", json=lines).status_code == 404
    assert outside(kasha).post(f"/api/feeds/{feed['key'][:-2]}xx", json=lines).status_code == 404
    c.delete(f"/api/banking/{momo['id']}/feeds/{feed['id']}")
    assert outside(kasha).post(f"/api/feeds/{feed['key']}", json=lines).status_code == 404
    assert outside(kasha).post(f"/api/feeds/{mail['key']}", json={"hello": 1}).json()["detail"]["code"] == "unknown_shape"
