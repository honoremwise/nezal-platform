"""Receipts and A4 invoices as each business designs them, and its logo."""

from .conftest import client_for
from .test_sales import sell, till  # noqa: F401  (till is a fixture)

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


def test_defaults_keep_the_old_receipt_and_add_an_invoice(till):
    c = till["c"]
    c.put("/api/business", json={"receipt_header": "Open every day", "receipt_footer": "Murakoze!"})
    d = c.get("/api/business").json()["designs"]
    assert d["receipt"]["paper"] == "80mm" and d["receipt"]["header_text"] == "<p>Open every day</p>"
    assert d["receipt"]["footer_text"] == "<p>Murakoze!</p>"
    assert d["invoice"]["paper"] == "a4" and d["invoice"]["title"] == "Invoice"
    assert [s["key"] for s in d["invoice"]["sections"]][:3] == ["business", "title", "meta"]


def test_the_owner_designs_the_invoice(till, kasha):
    c = till["c"]
    design = c.get("/api/business").json()["designs"]["invoice"]
    sections = [{"key": "lines", "show": False}, {"key": "business"}, {"key": "customer"}, {"key": "totals", "show": False},
                {"key": "bank", "show": True}]
    saved = c.put("/api/business/designs/invoice", json={
        **design, "paper": "a5", "accent": "#7c3aed", "font": "serif", "title": "Proforma", "logo": "right",
        "sections": sections, "details": {"sku": False}, "bank": "  BK 000-111-222\nMoMo 078 000 0000  ",
        "notes": "Payment within 30 days"}).json()["designs"]["invoice"]
    assert saved["paper"] == "a5" and saved["accent"] == "#7c3aed" and saved["title"] == "Proforma"
    keys = [s["key"] for s in saved["sections"]]
    assert keys[:5] == ["lines", "business", "customer", "totals", "bank"] and len(keys) == len(set(keys)) == 10
    shown = {s["key"]: s["show"] for s in saved["sections"]}
    assert shown["lines"] and shown["totals"]  # never hidden
    assert not shown["footer"]  # left out: hidden
    assert saved["details"]["sku"] is False and saved["details"]["tin"] is True
    assert saved["bank"] == "<p>BK 000-111-222</p><p>MoMo 078 000 0000</p>"  # plain lines become paragraphs
    # the receipt is untouched; the sale carries both designs
    sale = sell(till, (till["soda"], 1)).json()
    printed = c.get(f"/api/sales/{sale['id']}").json()
    assert printed["business"]["designs"]["invoice"]["title"] == "Proforma"
    assert printed["business"]["designs"]["receipt"]["paper"] == "80mm"
    # back to the default
    assert c.delete("/api/business/designs/invoice").json()["designs"]["invoice"]["title"] == "Invoice"

    for bad in ({"accent": "red"}, {"paper": "a3"}, {"details": {"secret": True}},
                {"sections": [{"key": "lines"}, {"key": "lines"}]}, {"title": "x" * 41}):
        assert c.put("/api/business/designs/invoice", json={**design, **bad}).status_code == 422, bad
    cashier = client_for(kasha, role="member")
    assert cashier.put("/api/business/designs/receipt", json=design).status_code == 403


def test_the_logo(till, kasha):
    c = till["c"]
    assert c.get("/api/business").json()["logo_url"] is None
    put = lambda client, data: client.put("/api/business/logo", content=data,  # noqa: E731
                                          headers={"Content-Type": "application/octet-stream"})
    assert put(c, b"<svg onload=alert(1)>").json()["detail"]["code"] == "logo_type"
    assert put(c, b"").json()["detail"]["code"] == "file_empty"
    assert put(c, PNG + b"0" * 300 * 1024).status_code == 413
    assert put(client_for(kasha, role="member"), PNG).status_code == 403
    url = put(c, PNG).json()["logo_url"]
    assert url == "/api/business/logo?v=1"
    got = client_for(kasha, role="member").get(url)
    assert got.status_code == 200 and got.content == PNG and got.headers["content-type"] == "image/png"
    assert got.headers["x-content-type-options"] == "nosniff"
    assert c.delete("/api/business/logo").json()["logo_url"] is None
    assert c.get("/api/business/logo").status_code == 404


def test_the_invoice_shows_the_customer_tin(till):
    c = till["c"]
    buyer = c.post("/api/customers", json={"name": "Inyange Hotel", "phone": "0788111222", "tin": "102345678",
                                           "address": "KG 7 Ave"}).json()
    sale = sell(till, (till["soda"], 2), customer_id=buyer["id"]).json()
    printed = c.get(f"/api/sales/{sale['id']}").json()
    assert printed["customer_tin"] == "102345678" and printed["customer_address"] == "KG 7 Ave"


def test_print_texts_keep_formatting_but_nothing_dangerous(till):
    c = till["c"]
    invoice = c.get("/api/business").json()["designs"]["invoice"]
    notes = '<p>Payment within <strong>30 days</strong>.</p><ul><li>No returns after 7 days</li></ul><script>alert(1)</script>'
    saved = c.put("/api/business/designs/invoice", json={**invoice, "notes": notes}).json()["designs"]["invoice"]
    assert saved["notes"] == "<p>Payment within <strong>30 days</strong>.</p><ul><li>No returns after 7 days</li></ul>"
    too_long = c.put("/api/business/designs/invoice", json={**invoice, "bank": "<p>" + "x" * 301 + "</p>"})
    assert too_long.status_code == 422
    logo_line = '<p><img src="data:image/png;base64,iVBORw0KGgo=" alt="stamp"></p><img src="https://tracker.example/p.png">'
    saved = c.put("/api/business/designs/invoice", json={**invoice, "footer_text": logo_line}).json()["designs"]["invoice"]
    assert saved["footer_text"] == '<p><img src="data:image/png;base64,iVBORw0KGgo=" alt="stamp"></p>'

