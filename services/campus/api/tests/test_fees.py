from datetime import date, timedelta
from decimal import Decimal

from app import fees

from .conftest import client_for, kigali_today

TODAY = kigali_today()


def setup(c):
    school = c.post("/api/schools", json={"code": "SCI", "name": "Computing"}).json()
    dept = c.post("/api/departments", json={"code": "CS", "name": "Computer Science", "school_id": school["id"]}).json()
    bit = c.post("/api/programmes", json={"code": "BIT", "name": "BSc IT", "department_id": dept["id"], "level": "bachelor",
                                          "duration_years": 3}).json()
    dit = c.post("/api/programmes", json={"code": "DIT", "name": "Diploma IT", "department_id": dept["id"], "level": "diploma",
                                          "duration_years": 2}).json()
    m1 = c.post("/api/modules", json={"code": "CS101", "title": "Programming", "department_id": dept["id"], "credits": 15}).json()
    m2 = c.post("/api/modules", json={"code": "CS102", "title": "Web", "department_id": dept["id"], "credits": 10}).json()
    m3 = c.post("/api/modules", json={"code": "CS103", "title": "Networks", "department_id": dept["id"], "credits": 10}).json()
    c.put(f"/api/programmes/{bit['id']}/curriculum", json=[
        {"module_id": m1["id"], "study_year": 1, "period_position": 1},
        {"module_id": m2["id"], "study_year": 1, "period_position": 1, "kind": "elective"},
        {"module_id": m3["id"], "study_year": 1, "period_position": 2}])
    start = TODAY - timedelta(days=60)
    year = c.post("/api/years", json={"name": "2026/2027", "starts_on": start.isoformat(),
                                      "ends_on": (start + timedelta(days=300)).isoformat(), "is_current": True, "periods": [
        {"name": "Semester 1", "starts_on": (start + timedelta(days=5)).isoformat(), "ends_on": (start + timedelta(days=130)).isoformat()},
        {"name": "Semester 2", "starts_on": (start + timedelta(days=150)).isoformat(), "ends_on": (start + timedelta(days=290)).isoformat()}]})
    assert year.status_code == 201, year.text
    students = []
    for first, prog in (("Aline", bit), ("Eric", bit), ("Diane", dit)):
        r = c.post("/api/students", json={"first_name": first, "last_name": "Test", "programme_id": prog["id"],
                                          "admitted_on": "2026-09-01"})
        students.append(r.json())
    return {"bit": bit, "dit": dit, "modules": (m1, m2, m3), "year": year.json(), "students": students}


def structure(c, w, **extra):
    r = c.post("/api/fees/structures", json={"year_id": w["year"]["id"], "name": "Fees 2026/2027", "lines": [
        {"name": "Tuition", "amount": "1,000,000", "due_on": TODAY.isoformat()}, {"name": "Registration", "amount": "50000"}], **extra})
    assert r.status_code == 201, r.text
    return r.json()


def test_money_rules():
    assert fees.money("150,000") == Decimal("150000.00") and fees.money("12.5") == Decimal("12.50")
    for bad in ("-3", "0", "abc", "1.234", "1e3x", ""):
        try:
            fees.money(bad)
            raise AssertionError(bad)
        except fees.Invalid:
            pass
    numbers = {"2026/00001": "a", "2026/00012": "b", "KUT/BIT/2026/0001": "c"}
    assert fees.find_reg_number("School fees 2026/00012, semester 1", numbers) == "b"
    assert fees.find_reg_number("for 2026/000012", numbers) is None
    assert fees.find_reg_number("2026/00001 and 2026/00012", numbers) is None
    assert fees.find_reg_number("kut/bit/2026/0001 momo", {k.upper(): v for k, v in numbers.items()}) == "c"


def test_bill_pay_confirm_and_balance(kut):
    c = client_for(kut)
    w = setup(c)
    s = structure(c, w)
    assert s["total"] == "1050000.00"
    billed = c.post(f"/api/fees/structures/{s['id']}/bill").json()
    assert billed["billed"] == 3 and billed["structure"]["invoices"] == 3
    assert c.post(f"/api/fees/structures/{s['id']}/bill").json()["billed"] == 0  # once per student
    aline = w["students"][0]
    acc = c.get(f"/api/fees/students/{aline['id']}").json()
    assert acc["account"]["balance"] == "1050000.00" and acc["account"]["cleared"] is False
    assert acc["invoices"][0]["number"].startswith("INV-") and acc["invoices"][0]["due_on"] == TODAY.isoformat()

    pay = {"student_id": aline["id"], "amount": "400000", "method": "mobile_money", "reference": "MP123456", "paid_on": TODAY.isoformat()}
    assert c.post("/api/fees/payments", json={**pay, "reference": None}).json()["detail"]["code"] == "reference_needed"
    p = c.post("/api/fees/payments", json=pay)
    assert p.status_code == 201, p.text
    assert p.json()["status"] == "pending" and p.json()["receipt_number"] is None
    assert c.post("/api/fees/payments", json=pay).json()["detail"]["code"] == "duplicate_reference"
    future = c.post("/api/fees/payments", json={**pay, "reference": "MP2", "paid_on": (TODAY + timedelta(days=3)).isoformat()})
    assert future.json()["detail"]["code"] == "paid_in_future"
    slip = c.put(f"/api/fees/payments/{p.json()['id']}/slip", content=b"%PDF-1.4 slip", headers={"X-File-Name": "momo.pdf"})
    assert slip.json()["has_slip"] is True
    assert c.get(f"/api/fees/payments/{p.json()['id']}/slip").content == b"%PDF-1.4 slip"
    acc = c.get(f"/api/fees/students/{aline['id']}").json()["account"]
    assert acc["pending"] == "400000.00" and acc["paid"] == "0.00"
    assert c.get(f"/api/fees/payments/{p.json()['id']}/receipt").status_code == 409

    confirmed = c.post(f"/api/fees/payments/{p.json()['id']}/confirm").json()
    assert confirmed["status"] == "confirmed" and confirmed["receipt_number"].startswith("RCT-")
    assert c.post(f"/api/fees/payments/{p.json()['id']}/confirm").status_code == 409
    receipt = c.get(f"/api/fees/payments/{p.json()['id']}/receipt").json()
    assert receipt["balance"] == "650000.00" and receipt["currency"] == "RWF"
    # 400,000 of 1,050,000 is under half: not cleared; a scholarship makes it.
    assert c.get(f"/api/fees/students/{aline['id']}").json()["account"]["cleared"] is False
    after = c.post("/api/fees/adjustments", json={"student_id": aline["id"], "kind": "scholarship", "amount": "200000",
                                                   "reason": "Merit"}).json()
    assert after["account"]["balance"] == "450000.00" and after["account"]["cleared"] is True
    charge = c.post("/api/fees/adjustments", json={"student_id": aline["id"], "kind": "charge", "amount": "20000",
                                                    "reason": "Library fine"}).json()
    assert charge["account"]["balance"] == "470000.00"
    removed = c.delete(f"/api/fees/adjustments/{charge['adjustments'][-1]['id']}").json()
    assert removed["account"]["balance"] == "450000.00"

    eric = w["students"][1]
    bad = c.post("/api/fees/payments", json={**pay, "student_id": eric["id"], "reference": "SLIP-9"})
    rejected = c.post(f"/api/fees/payments/{bad.json()['id']}/reject", json={"note": "Not on the bank statement"}).json()
    assert rejected["status"] == "rejected"
    # A rejected reference can be used again (the right slip this time).
    assert c.post("/api/fees/payments", json={**pay, "student_id": eric["id"], "reference": "SLIP-9"}).status_code == 201

    overview = c.get("/api/fees/overview").json()
    assert overview["totals"]["billed"] == "3150000.00" and overview["totals"]["paid"] == "400000.00"
    assert overview["totals"]["credits"] == "200000.00" and overview["pending_payments"] == 1
    assert {r["code"] for r in overview["programmes"]} == {"BIT", "DIT"}
    listed = c.get("/api/fees/payments", params={"status": "pending"}).json()
    assert listed["total"] == 1 and listed["items"][0]["reference"] == "SLIP-9"


def test_structures_for_one_programme_and_year(kut):
    c = client_for(kut)
    w = setup(c)
    s = structure(c, w, programme_id=w["dit"]["id"], study_year=1)
    assert c.post(f"/api/fees/structures/{s['id']}/bill").json()["billed"] == 1
    moved = c.put(f"/api/fees/structures/{s['id']}", json={"year_id": w["year"]["id"], "name": "Fees", "lines": s["lines"]})
    assert moved.status_code == 409 and moved.json()["detail"]["code"] == "structure_billed"
    renamed = c.put(f"/api/fees/structures/{s['id']}", json={"year_id": w["year"]["id"], "name": "DIT fees", "lines": s["lines"],
                                                             "programme_id": w["dit"]["id"], "study_year": 1})
    assert renamed.status_code == 200 and renamed.json()["name"] == "DIT fees"
    bad = c.post("/api/fees/structures", json={"year_id": w["year"]["id"], "name": "Bad", "lines": [{"name": "X", "amount": "-5"}]})
    assert bad.json()["detail"]["code"] == "amount_invalid"
    assert c.post("/api/fees/structures", json={"year_id": w["year"]["id"], "name": "DIT fees", "lines": s["lines"]}).status_code == 409


def test_bank_statement_import(kut):
    c = client_for(kut)
    w = setup(c)
    s = structure(c, w)
    c.post(f"/api/fees/structures/{s['id']}/bill")
    aline, eric = w["students"][0], w["students"][1]
    csv = ("Value Date,Narration,Reference,Credit\n"
           f"{TODAY.strftime('%d/%m/%Y')},School fees {aline['reg_number']},FT001,\"600,000\"\n"
           f"{TODAY.isoformat()},FEES {eric['reg_number']} SEM1,FT002,300000\n"
           f"{TODAY.isoformat()},Unknown payer,FT003,100000\n"
           f"{TODAY.isoformat()},Bank charges,FT004,-2500\n"
           f"31/02/2026,Fees {eric['reg_number']},FT005,100\n")
    checked = c.post("/api/fees/statement", content=csv, headers={"Content-Type": "text/plain"})
    assert checked.status_code == 200, checked.text
    body = checked.json()
    assert body["saved"] == 0 and body["counts"] == {"ready": 2, "unmatched": 1, "date_invalid": 1}
    assert c.get("/api/fees/payments", params={"status": "all"}).json()["total"] == 0
    saved = c.post("/api/fees/statement", params={"check_only": False}, content=csv, headers={"Content-Type": "text/plain"}).json()
    assert saved["saved"] == 2
    acc = c.get(f"/api/fees/students/{aline['id']}").json()
    assert acc["account"]["paid"] == "600000.00" and acc["payments"][0]["receipt_number"].startswith("RCT-")
    assert acc["payments"][0]["method"] == "bank_transfer" and acc["payments"][0]["source"] == "statement"
    again = c.post("/api/fees/statement", params={"check_only": False}, content=csv, headers={"Content-Type": "text/plain"}).json()
    assert again["saved"] == 0 and again["counts"]["already_in"] == 2
    bad = c.post("/api/fees/statement", content="name,phone\nA,1\n", headers={"Content-Type": "text/plain"})
    assert bad.status_code == 422 and bad.json()["detail"]["code"] == "statement_columns"


def test_registration_needs_clearance(kut):
    c = client_for(kut)
    w = setup(c)
    s = structure(c, w)
    c.post(f"/api/fees/structures/{s['id']}/bill")
    sem1 = w["year"]["periods"][0]["id"]
    aline, eric = w["students"][0], w["students"][1]
    m1, m2, m3 = w["modules"]
    view = c.get(f"/api/registration/{sem1}/students/{aline['id']}").json()
    assert [m["code"] for m in view["modules"]] == ["CS101", "CS102"] and view["registration"] is None
    refused = c.put(f"/api/registration/{sem1}/students/{aline['id']}", json={"electives": [m2["id"]]})
    assert refused.status_code == 409 and refused.json()["detail"]["code"] == "not_cleared"
    forced = c.put(f"/api/registration/{sem1}/students/{aline['id']}", json={"electives": [m2["id"]], "override_reason": "Sponsor letter"})
    assert forced.status_code == 200, forced.text
    reg = forced.json()["registration"]
    assert reg["cleared"] is False and reg["override_reason"] == "Sponsor letter" and set(reg["modules"]) == {m1["id"], m2["id"]}
    not_elective = c.put(f"/api/registration/{sem1}/students/{aline['id']}", json={"electives": [m3["id"]], "override_reason": "x"})
    assert not_elective.json()["detail"]["code"] == "not_an_elective"
    # Eric pays enough (half is the default share): the class registration takes him with the core modules.
    p = c.post("/api/fees/payments", json={"student_id": eric["id"], "amount": "525000", "method": "cash", "paid_on": TODAY.isoformat()}).json()
    c.post(f"/api/fees/payments/{p['id']}/confirm")
    bulk = c.post(f"/api/registration/{sem1}/bulk", json={"programme_id": w["bit"]["id"], "study_year": 1}).json()
    assert bulk == {"registered": 1, "already": 1, "not_cleared": []}
    listed = c.get(f"/api/registration/{sem1}/students", params={"programme_id": w["bit"]["id"], "study_year": 1}).json()
    regs = {s["name"]: s["registration"] for s in listed["students"]}
    assert regs["Eric Test"]["modules"] == [m1["id"]] and regs["Eric Test"]["cleared"] is True
    summary = c.get(f"/api/registration/{sem1}/summary").json()
    assert {(r["code"], r["registered"], r["students"]) for r in summary["classes"]} == {("BIT", 2, 2), ("DIT", 0, 1)}
    cancelled = c.post(f"/api/registration/{sem1}/students/{eric['id']}/cancel").json()
    assert cancelled["registration"]["status"] == "cancelled"
    # The clearance share is the university's.
    assert c.put("/api/fees/settings", json={"currency": "RWF", "clearance_percent": 0}).json()["clearance_percent"] == 0
    assert c.put(f"/api/registration/{sem1}/students/{w['students'][2]['id']}", json={}).status_code == 200
    # A period with registrations stays when the year is edited.
    y = w["year"]
    edit = {"name": y["name"], "starts_on": y["starts_on"], "ends_on": y["ends_on"], "is_current": True,
            "periods": [{"name": "Term 1", "starts_on": y["periods"][0]["starts_on"], "ends_on": y["periods"][0]["ends_on"]}]}
    assert c.put(f"/api/years/{y['id']}", json=edit).status_code == 200
    assert c.get(f"/api/registration/{sem1}/students/{aline['id']}").json()["period"]["name"] == "Term 1"
    empty = {**edit, "periods": []}
    assert c.put(f"/api/years/{y['id']}", json=empty).json()["detail"]["code"] == "period_in_use"


def test_finance_is_for_managers_and_stays_with_its_university(kut, inema):
    c = client_for(kut)
    w = setup(c)
    staff = client_for(kut, role="member", email="lecturer@example.rw", name="Lecturer")
    assert staff.get("/api/fees/overview").status_code == 403
    assert staff.get(f"/api/registration/{w['year']['periods'][0]['id']}/summary").status_code == 403
    other = client_for(inema, email="owner@inema.rw")
    assert other.get(f"/api/fees/students/{w['students'][0]['id']}").status_code in (404, 409)
    assert other.post("/api/fees/payments", json={"student_id": w["students"][0]["id"], "amount": "10", "method": "cash",
                                                  "paid_on": TODAY.isoformat()}).status_code == 404


def test_demo_fees():
    from sqlalchemy import func, select

    from app import demo
    from app.db import tenant_session
    from app.models import Invoice, Payment, Registration

    demo.seed(date(2026, 11, 29))
    with tenant_session(demo.org_id()) as db:
        assert db.scalar(select(func.count()).select_from(Invoice)) == 56
        assert db.scalar(select(func.count()).select_from(Payment)) > 10
        assert db.scalar(select(func.count()).select_from(Registration)) > 0


def test_late_payment_charges_per_missed_instalment(kut):
    c = client_for(kut)
    w = setup(c)
    c.put("/api/fees/settings", json={"currency": "RWF", "clearance_percent": 0})
    long_ago, recently, later = (TODAY - timedelta(days=40)), (TODAY - timedelta(days=3)), (TODAY + timedelta(days=30))
    s = c.post("/api/fees/structures", json={"year_id": w["year"]["id"], "name": "Instalments", "programme_id": w["bit"]["id"], "lines": [
        {"name": "Instalment 1", "amount": "400000", "due_on": long_ago.isoformat()},
        {"name": "Instalment 2", "amount": "300000", "due_on": recently.isoformat()},
        {"name": "Instalment 3", "amount": "300000", "due_on": later.isoformat()}]}).json()
    assert c.post(f"/api/fees/structures/{s['id']}/bill").json()["billed"] == 2
    aline, eric, _ = w["students"]
    paid = c.post("/api/fees/payments", json={"student_id": aline["id"], "amount": "400000", "method": "bank_slip",
                                               "reference": "SLIP-1", "paid_on": long_ago.isoformat()}).json()
    c.post(f"/api/fees/payments/{paid['id']}/confirm")

    assert c.get("/api/fees/late-charges").json() == {"year": {"id": w["year"]["id"], "name": "2026/2027"}, "rule": False, "charges": []}
    bad = c.put("/api/fees/settings", json={"currency": "RWF", "clearance_percent": 0, "late_penalty_kind": "percent", "late_penalty_value": "150"})
    assert bad.json()["detail"]["code"] == "percent_too_high"
    saved = c.put("/api/fees/settings", json={"currency": "RWF", "clearance_percent": 0, "late_penalty_kind": "percent",
                                              "late_penalty_value": "5", "late_grace_days": 7, "payment_instructions": "Bank of Kigali 000-111"})
    assert saved.json()["late_grace_days"] == 7 and saved.json()["payment_instructions"] == "Bank of Kigali 000-111"
    # A save without these fields keeps them.
    assert c.put("/api/fees/settings", json={"currency": "RWF", "clearance_percent": 10}).json()["late_penalty_kind"] == "percent"

    # Instalment 1 is 40 days late: Eric paid nothing (5% of 400,000); Aline paid it. Instalment 2 is within the 7 days' grace.
    preview = c.get("/api/fees/late-charges").json()["charges"]
    assert [(x["name"], x["due_on"], x["overdue"], x["amount"]) for x in preview] == [
        ("Eric Test", long_ago.isoformat(), "400000.00", "20000.00")]
    assert c.post("/api/fees/late-charges", json={}).json() == {"charged": 1}
    assert c.get("/api/fees/late-charges").json()["charges"] == []  # never charged twice
    acc = c.get(f"/api/fees/students/{eric['id']}").json()
    assert acc["account"]["charges"] == "20000.00"
    assert "Late payment" in acc["adjustments"][0]["reason"]

    # With no grace, instalment 2 is late for both (a fixed charge this time).
    c.put("/api/fees/settings", json={"currency": "RWF", "clearance_percent": 0, "late_penalty_kind": "fixed", "late_penalty_value": "10000",
                                      "late_grace_days": 0})
    preview = c.get("/api/fees/late-charges").json()["charges"]
    assert sorted((x["name"], x["overdue"], x["amount"]) for x in preview) == [
        ("Aline Test", "300000.00", "10000.00"), ("Eric Test", "700000.00", "10000.00")]
