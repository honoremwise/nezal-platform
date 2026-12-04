"""The business's data exported whole (owners and administrators); the getting-started steps ticked as the books fill."""

import csv
import io
import zipfile
from datetime import date

from .conftest import client_for
from .test_finance import customer


def test_export_everything_and_getting_started(kasha):
    c = client_for(kasha)
    first = c.get("/api/onboarding").json()
    assert first["done"] is False and first["count"] == 0 and first["of"] == 7
    c.put("/api/company", json={"tin": "101010101", "address": "KN 3 Rd", "vat_registered": True})
    hotel = customer(c)
    c.post("/api/invoices", params={"approve": True}, json={"contact_id": hotel["id"], "date": date.today().isoformat(),
                                                           "lines": [{"description": "Rooms", "unit_price": 90_000}]})
    steps = {s["key"]: s["done"] for s in c.get("/api/onboarding").json()["steps"]}
    assert steps["company"] and steps["contacts"] and steps["invoice"] and not steps["opening"]

    clerk = client_for(kasha, role="member", email="clerk@kasha.rw", name="Claire Clerk", app_role="manager")
    assert clerk.get("/api/export.zip").json()["detail"]["code"] == "owners_only"
    got = c.get("/api/export.zip")
    assert got.status_code == 200 and got.headers["content-type"] == "application/zip"
    z = zipfile.ZipFile(io.BytesIO(got.content))
    assert {"README.txt", "accounts.csv", "invoices.csv", "invoice_lines.csv", "journals.csv", "history.csv"} <= set(z.namelist())
    invoices = list(csv.DictReader(io.StringIO(z.read("invoices.csv").decode("utf-8-sig"))))
    assert len(invoices) == 1 and invoices[0]["total"] == "90000"
