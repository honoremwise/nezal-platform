"""Super admins design Nezal's invoices; owners and super admins open them to view and print."""

from datetime import date

from sqlalchemy import select

from app import billing, mailer
from app.models import Invoice

from .conftest import admin_signed_in, csrf_of, enter_code, make_user, sign_in
from .test_billing import at, billed_company, price

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


def form(csrf, **changes):
    data = {"csrf": csrf, "paper": "a4", "title": "Tax invoice", "accent": "#123456", "font": "serif", "size": "normal",
            "align": "left", "logo": "right", "seller": "Nezal Ltd\nKigali\nTIN 999999999", "bank": "BK 000-111",
            "notes": "Prices include VAT.", "footer_text": "Murakoze",
            "detail_period": "on", "detail_due": "on", "detail_users": "on", "detail_customer_tin": "on",
            "detail_customer_address": "on", "detail_customer_contact": "on"}
    order = ["title", "seller", "customer", "meta", "lines", "totals", "bank", "notes", "status", "footer"]
    for i, key in enumerate(order, 1):
        data[f"pos_{key}"] = str(i)
        if key not in ("notes",):
            data[f"show_{key}"] = "on"
    data.update(changes)
    return data


def issued(db):
    price(db, "pos", (1, None, 20000), model="per_business")
    org = billed_company(db)
    billing.run_billing(db, at(date(2030, 3, 5)))
    return org, db.scalar(select(Invoice))


def test_super_admin_designs_and_the_owner_prints(client, db):
    org, invoice = issued(db)
    # The email carries a link to the invoice.
    body = next(m for m in mailer.OUTBOX if m["To"] == "aline@umucyo.rw" and "NZ-" in m["Subject"]).get_content()
    assert f"/invoices/{invoice.id}" in body

    admin_signed_in(client, db)
    page = client.get("/admin/invoice-design")
    assert page.status_code == 200 and "Invoice design" in page.text
    csrf = csrf_of(client, "/admin/invoice-design")
    # The preview follows the form before it is saved.
    preview = client.get("/admin/invoice-design/preview", params={k: v for k, v in form(csrf).items() if k != "csrf"})
    assert "Tax invoice" in preview.text and "--accent: #123456" in preview.text and invoice.number in preview.text
    assert "Prices include VAT." not in preview.text  # notes left unticked
    assert client.post("/admin/invoice-design", data=form(csrf, accent="red")).status_code == 422
    saved = client.post("/admin/invoice-design", data=form(csrf), follow_redirects=False)
    assert saved.status_code == 303
    client.post(f"/admin/companies/{org.id}/billing",
                data={"csrf": csrf, "due_on": "2030-04-10", "tin": "102 345 678", "billing_address": "KG 7 Ave"})
    # Logo: pictures only.
    bad = client.post("/admin/invoice-design/logo", data={"csrf": csrf}, files={"logo": ("x.svg", b"<svg onload=1>", "image/svg+xml")})
    assert bad.status_code == 422
    client.post("/admin/invoice-design/logo", data={"csrf": csrf}, files={"logo": ("nezal.png", PNG, "image/png")})
    logo = client.get("/invoice-logo")
    assert logo.content == PNG and logo.headers["x-content-type-options"] == "nosniff"

    # The super admin's print view, in the saved design.
    printed = client.get(f"/invoices/{invoice.id}").text.split("<body", 1)[1]
    assert "Tax invoice" in printed and "TIN: 102345678" in printed and "KG 7 Ave" in printed and "BK 000-111" in printed
    assert printed.index("Nezal Ltd") < printed.index("Umucyo Pharmacy") < printed.index(invoice.number)
    assert "/invoice-logo?v=1" in printed and "Murakoze" in printed

    # The owner sees it from home and can open it; someone from another company cannot.
    owner = type(client)(client.app, base_url=str(client.base_url))
    sign_in(owner)
    enter_code(owner)
    assert f"/invoices/{invoice.id}" in owner.get("/home?stay=1").text
    mine = owner.get(f"/invoices/{invoice.id}")
    assert mine.status_code == 200 and "Tax invoice" in mine.text and "20,000 RWF" in mine.text
    make_user(db, email="eric@other.rw", orgs=("Other Shop",))
    stranger = type(client)(client.app, base_url=str(client.base_url))
    sign_in(stranger, email="eric@other.rw")
    enter_code(stranger)
    assert stranger.get(f"/invoices/{invoice.id}").status_code == 404
    signed_out = type(client)(client.app, base_url=str(client.base_url))
    assert signed_out.get(f"/invoices/{invoice.id}", follow_redirects=False).headers["location"].startswith("/login")

    # Back to the default.
    client.post("/admin/invoice-design/reset", data={"csrf": csrf})
    assert "Tax invoice" not in client.get(f"/invoices/{invoice.id}").text


def test_only_super_admins_design(client, db):
    make_user(db)
    sign_in(client)
    enter_code(client)
    assert client.get("/admin/invoice-design").status_code == 404
