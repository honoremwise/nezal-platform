"""Payment requests: the company's suppliers and beneficiaries (added or uploaded), its funding accounts, the form with
its lines of amounts and their total, and approvers asking the requester for changes."""

import io

from .conftest import client_for
from .test_files import PNG, upload
from .test_requests import HR_MANAGER, STAFF, desk, rtype

CEO = "patrick@kasha.rw"


def _setup(kasha):
    c = client_for(kasha)
    finance = desk(c, "Finance and travel")
    payment = rtype(finance, "Payment request")
    assert [(f["key"], f["kind"]) for f in payment["fields"]] == [
        ("payment_kind", "select"), ("source_of_funds", "account"), ("motif", "textarea"), ("payee", "supplier"),
        ("destination", "text"), ("amounts", "items"), ("documents", "file")]
    return c, finance, payment


def test_suppliers_are_added_uploaded_and_picked(kasha):
    c, _, _ = _setup(kasha)
    made = c.post("/api/suppliers", json={"name": "Kigali Office Supplies", "bank_name": "Bank of Kigali",
                                          "account_number": "000400012345", "tin": "101234567"})
    assert made.status_code == 201 and made.json()["pay_to"] == "Bank of Kigali 000400012345"
    assert c.post("/api/suppliers", json={"name": "kigali office supplies"}).json()["detail"]["code"] == "duplicate_name"
    assert c.post("/api/suppliers", json={"name": "X", "email": "not an email"}).status_code == 422

    sheet = ("Supplier name;Type;Bank;Account number;MoMo;TIN;Email\n"
             "Kigali Office Supplies;supplier;;;0788000111;;\n"  # already there: gets the MoMo number, keeps the bank
             "Jean Uwimana;Beneficiary;;;0788123456;;\n"
             ";supplier;;;;;\n"
             "Bad Mail Ltd;supplier;;;;;nope\n").encode()
    done = upload(c, "suppliers.csv", sheet, "/api/suppliers/import").json()
    assert (done["added"], done["updated"], done["skipped_count"]) == (1, 1, 2)
    assert [s["reason"] for s in done["skipped"]] == ["name_missing", "invalid_email"]
    listed = {s["name"]: s for s in c.get("/api/suppliers").json()}
    assert listed["Kigali Office Supplies"]["pay_to"] == "Bank of Kigali 000400012345 · MoMo 0788000111"
    assert listed["Jean Uwimana"]["kind"] == "beneficiary"

    from openpyxl import Workbook
    wb = Workbook()
    wb.active.append(["Name", "Kind", "Bank name", "Account number"])
    wb.active.append(["Akagera Fuel", "supplier", "Equity Bank", 4002100567])
    out = io.BytesIO()
    wb.save(out)
    assert upload(c, "suppliers.xlsx", out.getvalue(), "/api/suppliers/import").json()["added"] == 1
    assert any(s["account_number"] == "4002100567" for s in c.get("/api/suppliers?q=akagera").json())
    assert upload(c, "x.csv", b"bank,account\nBK,1\n", "/api/suppliers/import").json()["detail"]["code"] == "name_column_missing"
    assert c.get("/api/suppliers/template.csv").text.startswith("name,kind,bank_name")

    # Staff pick from the list but do not change it.
    staff = client_for(kasha, role="member", email=STAFF, name="Olivier Niyonzima")
    assert len(staff.get("/api/suppliers").json()) == 3
    assert staff.post("/api/suppliers", json={"name": "Mine"}).status_code == 403
    assert upload(staff, "s.csv", b"name\nMine\n", "/api/suppliers/import").status_code == 403
    assert staff.post("/api/funding-accounts", json={"name": "Mine"}).status_code == 403


def test_a_payment_request_with_its_total_and_changes_asked(kasha, outbox):
    c, finance, payment = _setup(kasha)
    main = c.post("/api/funding-accounts", json={"name": "Main account", "number": "000400011111"}).json()
    office = c.post("/api/suppliers", json={"name": "Kigali Office Supplies", "momo_number": "0788000111"}).json()
    c.put(f"/api/types/{payment['id']}", json={**payment, "approvers": [
        {"email": HR_MANAGER, "name": "HR manager"},
        {"email": CEO, "name": "CEO", "when": {"field": "amounts", "op": "gt", "value": "300000"}}]})

    staff = client_for(kasha, role="member", email=STAFF, name="Olivier Niyonzima")
    invoice = upload(staff, "invoice.png", PNG).json()
    answers = {"payment_kind": "Paying someone", "source_of_funds": main["id"], "motif": "Paper and ink",
               "payee": {"id": office["id"]}, "destination": "MoMo 0788000111",
               "amounts": [{"description": "Paper", "amount": 200000}, {"description": "Ink", "amount": 50000},
                           {"description": "", "amount": None}],
               "documents": [{"id": invoice["id"], "claim": invoice["claim"]}]}
    raise_it = lambda a: staff.post("/api/tickets", json={"desk_id": finance["id"], "type_id": payment["id"], "answers": a})  # noqa: E731
    t = raise_it(answers).json()
    got = {a["key"]: a for a in t["answers"]}
    assert got["amounts"]["value"] == {"lines": [{"description": "Paper", "amount": 200000}, {"description": "Ink", "amount": 50000}],
                                       "total": 250000}
    assert got["source_of_funds"]["value"] == "Main account" and got["source_of_funds"]["detail"] == "000400011111"
    assert got["payee"]["value"] == "Kigali Office Supplies" and got["payee"]["detail"] == "MoMo 0788000111"
    assert [a["name"] for a in t["approvals"]] == ["HR manager"]  # 250,000: the CEO is not needed
    assert "Total: 250,000 RWF" in outbox[-1].get_content()
    # Checked: a total is never trusted, a line needs both parts, a supplier from another list is refused.
    answers_again = {**answers, "documents": []}  # the invoice went with the first request
    assert raise_it({**answers_again, "amounts": [{"description": "Paper", "amount": -5}]}).json()["detail"]["code"] == "invalid_answer"
    assert raise_it({**answers_again, "amounts": []}).json()["detail"] == {"code": "answer_required", "field": "answers.amounts"}
    assert raise_it({**answers_again, "payee": {"id": main["id"]}}).json()["detail"]["field"] == "answers.payee"
    typed = raise_it({**answers_again, "payee": {"name": "Someone new"}}).json()
    assert {a["key"]: a for a in typed["answers"]}["payee"]["value"] == "Someone new"

    # The approver asks for a change (saying what), the requester changes the form and sends it again.
    hr = client_for(kasha, role="member", email=HR_MANAGER, name="Grace Mukeshimana")
    assert hr.post(f"/api/tickets/{t['id']}/decide", json={"approve": False, "changes": True}).json()["detail"]["code"] == "note_required"
    asked = hr.post(f"/api/tickets/{t['id']}/decide", json={"approve": False, "changes": True, "note": "Add the toner, please."}).json()
    assert asked["status"] == "changes" and asked["approvals"][0]["decision"] == "changes" and asked["form"] is None
    assert outbox[-1]["To"] == STAFF and "Add the toner" in outbox[-1].get_content()
    mine = staff.get(f"/api/tickets/{t['id']}").json()
    assert [f["key"] for f in mine["form"]][0] == "payment_kind"
    assert hr.put(f"/api/tickets/{t['id']}/answers", json={"answers": answers}).status_code == 403

    changed = {**answers, "amounts": [*answers["amounts"][:2], {"description": "Toner", "amount": 120000}],
               "documents": [{"id": invoice["id"]}]}  # the file already sent is kept by its id
    again = staff.put(f"/api/tickets/{t['id']}/answers", json={"answers": changed}).json()
    assert again["status"] == "approval" and {a["key"]: a for a in again["answers"]}["amounts"]["value"]["total"] == 370000
    assert [a["name"] for a in again["approvals"]] == ["HR manager", "CEO"]  # over 300,000 now: the CEO too
    assert "Changed by Olivier Niyonzima" in again["messages"][-1]["body"] and "Toner" in again["messages"][-1]["body"]
    assert {a["key"]: a for a in again["answers"]}["documents"]["value"][0]["name"] == "invoice.png"
    assert outbox[-1]["To"] == HR_MANAGER  # asked again, from the first step
    assert staff.put(f"/api/tickets/{t['id']}/answers", json={"answers": changed}).json()["detail"]["code"] == "no_changes_asked"

    hr.post(f"/api/tickets/{t['id']}/decide", json={"approve": True})
    ceo = client_for(kasha, role="member", email=CEO, name="Patrick")
    done = ceo.post(f"/api/tickets/{t['id']}/decide", json={"approve": True}).json()
    assert done["status"] == "new"
