"""Documents to sign or acknowledge: sending, signing with proof, declining, records and reminders."""

import hashlib
from datetime import timedelta

import pytest

from app import notify, reminders
from app.routes.api import today

from .conftest import client_for
from .test_hr import hire

PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF"


@pytest.fixture(autouse=True)
def empty_outbox():
    notify.OUTBOX.clear()
    yield


def test_a_policy_for_everyone_and_a_contract_to_sign(kasha):
    c = client_for(kasha)
    c.put("/api/settings", json={"work_days": [1, 2, 3, 4, 5], "annual_leave_days": 18, "hr_email": "hr@kasha.rw"})
    eric = hire(c, email="eric@kasha.rw")
    hire(c, "Aline", "Uwase", email="aline@kasha.rw")
    policy = c.post("/api/signing/documents", json={"title": "Code of conduct", "audience": "everyone", "include_new": True,
                                                    "due_date": str(today() + timedelta(days=2))}).json()
    assert c.post(f"/api/signing/documents/{policy['id']}/send").json()["detail"]["code"] == "file_missing"
    up = c.post(f"/api/signing/documents/{policy['id']}/file", params={"filename": "conduct.pdf"}, content=PDF)
    assert up.json()["sha256"] == hashlib.sha256(PDF).hexdigest() and up.json()["filename"] == "conduct.pdf"
    sent = c.post(f"/api/signing/documents/{policy['id']}/send").json()
    assert (sent["total"], sent["signed"], sent["status"]) == (2, 0, "open")
    assert sorted(m["To"] for m in notify.OUTBOX) == ["aline@kasha.rw", "eric@kasha.rw"]
    assert c.post(f"/api/signing/documents/{policy['id']}/file", content=PDF).json()["detail"]["code"] == "document_sent"

    me = client_for(kasha, role="member", email="eric@kasha.rw")
    mine = me.get("/api/me/signing").json()
    assert [(m["document"]["title"], m["status"], m["can_act"]) for m in mine] == [("Code of conduct", "pending", True)]
    assert me.get(f"/api/signing/documents/{policy['id']}/file").headers["content-type"] == "application/pdf"
    assert client_for(kasha, role="member", email="x@kasha.rw").get(f"/api/signing/documents/{policy['id']}/file").status_code == 404
    sid = mine[0]["id"]
    assert me.post(f"/api/me/signing/{sid}/sign", json={"name": "Eric Mugisha", "agree": False}).json()["detail"]["code"] == "must_agree"
    assert me.post(f"/api/me/signing/{sid}/sign", json={"name": "Someone Else", "agree": True}).json()["detail"]["code"] == "name_mismatch"
    assert me.post(f"/api/me/signing/{sid}/decline", json={"reason": "no"}).json()["detail"]["code"] == "cannot_decline"
    signed = me.post(f"/api/me/signing/{sid}/sign", json={"name": "  eric   MUGISHA ", "agree": True},
                     headers={"User-Agent": "Test browser", "X-Forwarded-For": "41.186.1.2"}).json()
    assert (signed["status"], signed["signed_name"], signed["ip"]) == ("signed", "eric MUGISHA", "41.186.1.2")
    record = me.get(f"/api/signing/signatures/{sid}/record.pdf")
    assert record.status_code == 200 and record.content.startswith(b"%PDF")
    docs = me.get(f"/api/employees/{eric['id']}/documents").json()
    assert [d["name"] for d in docs] == ["Acknowledged: Code of conduct"]
    assert me.post(f"/api/me/signing/{sid}/sign", json={"name": "Eric Mugisha", "agree": True}).json()["detail"]["code"] == "already_signed"

    # Someone who joins later gets the policy; reminders go out once.
    hire(c, "New", "Person", email="new@kasha.rw", hire_date=str(today()))
    notify.OUTBOX.clear()
    reminders.run_for(str(kasha.id), today())
    to = sorted(m["To"] for m in notify.OUTBOX if "Code of conduct" in m["Subject"])
    assert to == ["aline@kasha.rw", "new@kasha.rw", "new@kasha.rw"] or to == ["aline@kasha.rw", "new@kasha.rw"]
    detail = c.get(f"/api/signing/documents/{policy['id']}").json()
    assert (detail["total"], detail["signed"]) == (3, 1)
    assert c.delete(f"/api/signing/documents/{policy['id']}").json()["detail"]["code"] == "document_signed"

    contract = c.post("/api/signing/documents", json={"title": "Employment contract", "kind": "sign", "employee_ids": [eric["id"]]}).json()
    c.post(f"/api/signing/documents/{contract['id']}/file", params={"filename": "contract.pdf"}, content=PDF)
    c.post(f"/api/signing/documents/{contract['id']}/send")
    sid2 = next(m["id"] for m in me.get("/api/me/signing").json() if m["status"] == "pending")
    notify.OUTBOX.clear()
    declined = me.post(f"/api/me/signing/{sid2}/decline", json={"reason": "The salary is wrong"}).json()
    assert declined["status"] == "declined" and [m["To"] for m in notify.OUTBOX] == ["hr@kasha.rw"]
    assert me.get("/api/signing/documents").status_code == 403
