"""The company's own payslip look (logo, colour, details, signature), year-to-date totals, and emailing one payslip again."""

import base64
import io

from app import notify, pdf

from .conftest import approve_payroll, client_for
from .test_pay_documents import setup

# A tiny valid JPEG (1x1 pixel, grey).
JPEG = base64.b64decode(
    "/9j/4AAQSkZJRgABAQEASABIAAD/2wBDAP//////////////////////////////////////////////////////////////////////////////////////"
    "wgALCAABAAEBAREA/8QAFBABAAAAAAAAAAAAAAAAAAAAAP/aAAgBAQABPxA=")


def test_jpeg_size_and_picture_in_pdf():
    assert pdf.jpeg_size(JPEG) == (1, 1, 1)
    assert pdf.jpeg_size(b"\x89PNG....") is None
    page = pdf.Page().image(40, 40, 100, 40, JPEG)
    out = pdf.build([page])
    assert b"/Subtype /Image" in out and b"/DCTDecode" in out and b"/XObject << /Im1 " in out


def test_a_company_designs_its_payslip(kasha):
    c = client_for(kasha)
    eric, _ = setup(c)
    assert c.get("/api/settings/payslip/preview.pdf").json()["detail"]["code"] == "no_payslip"
    design = c.get("/api/settings/payslip").json()
    assert design["color"] == "#0b7a5c" and design["has_logo"] is False

    staff = client_for(kasha, role="member", email="eric@kasha.rw")
    assert staff.put("/api/settings/payslip", json={"color": "#112233"}).status_code == 403
    assert c.put("/api/settings/payslip", json={"color": "blue"}).status_code == 422
    saved = c.put("/api/settings/payslip", json={"color": "#1f3a8a", "address": "KN 4 Ave, Kigali", "tin": "102345678",
                                                 "signer_name": "Grace Uwimana", "signer_title": "HR Manager",
                                                 "footer": "Confidential", "hide_brand": True}).json()
    assert (saved["color"], saved["tin"], saved["hide_brand"]) == ("#1f3a8a", "102345678", True)
    assert c.put("/api/settings/payslip/logo", json={"jpeg_base64": base64.b64encode(b"not a picture").decode()}
                 ).json()["detail"]["code"] == "not_a_jpeg"
    assert c.put("/api/settings/payslip/logo", json={"jpeg_base64": base64.b64encode(JPEG).decode()}).json()["has_logo"] is True
    assert c.get("/api/settings/payslip/logo.jpg").content == JPEG

    # Two months: the second payslip shows the year so far.
    september = c.post("/api/payroll/runs", json={"month": "2026-09"}).json()
    approve_payroll(kasha, september["id"])
    october = c.post("/api/payroll/runs", json={"month": "2026-10"}).json()
    slip = next(s for s in october["slips"] if s["employee"] == "Eric Mugisha")
    from app.db import tenant_session
    from app.models import Payslip
    from app.routes.pay_documents import year_to_date
    with tenant_session(kasha.id) as db:
        ytd = year_to_date(db, db.get(Payslip, __import__("uuid").UUID(slip["id"])))
    assert ytd["periods"] == 2 and ytd["gross"] == 1_000_000

    out = c.get(f"/api/payslips/{slip['id']}/payslip.pdf")
    assert out.status_code == 200 and b"/DCTDecode" in out.content  # the logo is in it
    preview = c.get("/api/settings/payslip/preview.pdf")
    assert preview.status_code == 200 and preview.content.startswith(b"%PDF")
    assert c.delete("/api/settings/payslip/logo").json()["has_logo"] is False


def test_hr_emails_one_payslip_again(kasha):
    c = client_for(kasha)
    eric, _ = setup(c)
    run = c.post("/api/payroll/runs", json={"month": "2026-09"}).json()
    slip = next(s for s in run["slips"] if s["employee"] == "Eric Mugisha")
    assert c.post(f"/api/payslips/{slip['id']}/email").json()["detail"]["code"] == "approve_first"
    approve_payroll(kasha, run["id"])
    c.post(f"/api/payroll/runs/{run['id']}/email-payslips")
    notify.OUTBOX.clear()
    staff = client_for(kasha, role="member", email="eric@kasha.rw")
    assert staff.post(f"/api/payslips/{slip['id']}/email").status_code == 403
    # Asked again, twice: sent each time, unlike the whole payroll's emails.
    for _ in range(2):
        sent = c.post(f"/api/payslips/{slip['id']}/email")
        assert sent.status_code == 200 and sent.json() == {"sent": True, "to": "eric@kasha.rw"}
    mails = [m for m in notify.OUTBOX if m["To"] == "eric@kasha.rw"]
    assert len(mails) == 2 and [a.get_filename() for a in mails[0].iter_attachments()] == ["payslip-2026-09.pdf"]
    history = c.get("/api/change-log", params={"employee_id": eric["id"], "entity": "payslip"}).json()
    assert [(h["action"], h["label"]) for h in history] == [("emailed", "September 2026 · eric@kasha.rw")] * 2
