"""Other programs with API keys (read only, or changes too; revoked); moving in from QuickBooks or a spreadsheet:
accounts, customers, products with stock, the opening trial balance, open invoices. Previewed first, then saved."""

from datetime import date, timedelta

from fastapi.testclient import TestClient

from app.main import app

from .conftest import client_for
from .test_finance import acc

D = (date.today() - timedelta(days=40)).isoformat()


def program(business, key=None):
    c = TestClient(app, base_url=f"http://finance.{business.slug}.localhost")
    if key:
        c.headers["Authorization"] = f"Bearer {key}"
    return c


def test_api_keys(kasha, simba):
    owner = client_for(kasha)
    clerk = client_for(kasha, role="member", email="clerk@kasha.rw", name="Claire Clerk", app_role="manager")
    assert clerk.post("/api/api-keys", json={"name": "Website"}).json()["detail"]["code"] == "owners_only"
    read = owner.post("/api/api-keys", json={"name": "Power BI", "scope": "read"}).json()
    write = owner.post("/api/api-keys", json={"name": "Website shop", "scope": "write"}).json()
    assert read["key"].startswith(f"nzf_{kasha.id.hex}_") and "key" not in owner.get("/api/api-keys").json()[0]

    reader = program(kasha, read["key"])
    assert reader.get("/api/accounts").status_code == 200
    assert reader.post("/api/contacts", json={"kind": "customer", "name": "X"}).json()["detail"]["code"] == "read_only_key"
    writer = program(kasha, write["key"])
    made = writer.post("/api/contacts", json={"kind": "customer", "name": "Online buyer"})
    assert made.status_code == 201  # no CSRF cookie needed with a key
    assert program(simba, write["key"]).get("/api/accounts").status_code == 401  # another company's address
    assert program(kasha, write["key"][:-3] + "abc").get("/api/accounts").status_code == 401
    owner.delete(f"/api/api-keys/{write['id']}")
    assert writer.get("/api/accounts").status_code == 401
    assert program(kasha).post("/api/contacts", json={"kind": "customer", "name": "Y"}).status_code == 403  # no key, no cookie: CSRF
    assert owner.get("/api/api-keys").json()[0]["revoked"] or owner.get("/api/api-keys").json()[1]["revoked"]


def send(c, what, text, **params):
    return c.post(f"/api/import/{what}", content=text.encode(), headers={"X-File-Name": f"{what}.csv"}, params=params).json()


def test_moving_in_from_quickbooks(kasha):
    c = client_for(kasha)
    accounts = ("Account,Type,Detail Type,Description,Balance\n"
                "Petty cash,Bank,Cash on hand,,\nOffice furniture,Fixed Assets,Furniture,,\nConsulting income,Income,Service fee income,,\n"
                "Accounts Receivable (A/R),Accounts receivable (A/R),,,\nWeird,Something,,,\n")
    before = len(c.get("/api/accounts").json())
    looked = send(c, "accounts", accounts, preview=True)
    assert (looked["created"], looked["existing"], looked["saved"]) == (3, 1, False)
    assert [s["reason"] for s in looked["skipped"]] == ["unknown_type"]
    assert len(c.get("/api/accounts").json()) == before  # a preview changes nothing
    assert send(c, "accounts", accounts)["created"] == 3
    furniture = next(a for a in c.get("/api/accounts").json() if a["name"] == "Office furniture")
    assert (furniture["type"], furniture["detail"]) == ("asset", "fixed_asset")
    assert send(c, "accounts", accounts)["created"] == 0  # again: already there

    people = send(c, "contacts", "Customer,Email,Phone,Terms,Tax ID\nKigali Hotels,pay@kh.rw,0788 111 222,Net 15,102030405\n", kind="customer")
    assert people["created"] == 1
    hotel = next(x for x in c.get("/api/contacts").json() if x["name"] == "Kigali Hotels")
    assert (hotel["terms_days"], hotel["tin"]) == (15, "102030405")

    items = send(c, "items", "Product/Service Name,Type,Sales Price / Rate,Purchase Cost,Qty On Hand,SKU\n"
                             "Cement 50 kg,Inventory,15000,10000,20,CEM-50\nDesign work,Service,50000,,,\n", on=D)
    assert items["created"] == 2
    cement = next(i for i in c.get("/api/stock").json()["items"] if i["name"] == "Cement 50 kg")
    assert (cement["on_hand"], cement["value"]) == (20, 200_000)

    tb = send(c, "opening", "Account,Debit,Credit\nMain bank account,5000000,\nAccounts Receivable,800000,\nOwner's capital,,4000000\n"
                            "Total,5800000,4000000\n", on=D)
    assert [s["reason"] for s in tb["skipped"]] == ["use_open_documents"]
    assert acc(c, "1000")["balance"] == 5_000_000 and acc(c, "3000")["balance"] == 4_000_000

    open_invoices = "Customer,Num,Date,Due Date,Open Balance\nKigali Hotels,1001," + D + ",,800000\n"
    assert send(c, "invoices", open_invoices)["created"] == 1
    assert send(c, "invoices", open_invoices)["existing"] == 1
    inv = c.get("/api/invoices", params={"status": "open"}).json()["documents"][0]
    assert (inv["reference"], inv["total"], inv["due"]) == ("1001", 800_000, 800_000)
    assert acc(c, "1100")["balance"] == 800_000 and acc(c, "3100")["balance"] == 200_000 + 1_000_000 + 800_000
    trial = c.get("/api/reports/trial-balance").json()
    assert trial["debit"] == trial["credit"]
