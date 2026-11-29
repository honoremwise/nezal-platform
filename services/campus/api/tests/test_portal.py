from datetime import date, timedelta

import pytest

from app import accounts

from .conftest import client_for, kigali_today

TODAY = kigali_today()
EMAIL = "belyse@example.rw"


def setup(c):
    school = c.post("/api/schools", json={"code": "SCI", "name": "Computing"}).json()
    dept = c.post("/api/departments", json={"code": "CS", "name": "Computer Science", "school_id": school["id"]}).json()
    bit = c.post("/api/programmes", json={"code": "BIT", "name": "BSc IT", "department_id": dept["id"], "level": "bachelor",
                                          "duration_years": 3}).json()
    m1 = c.post("/api/modules", json={"code": "CS101", "title": "Programming", "department_id": dept["id"], "credits": 15}).json()
    m2 = c.post("/api/modules", json={"code": "CS102", "title": "Web", "department_id": dept["id"], "credits": 10}).json()
    c.put(f"/api/programmes/{bit['id']}/curriculum", json=[{"module_id": m1["id"], "study_year": 1, "period_position": 1},
                                                           {"module_id": m2["id"], "study_year": 1, "period_position": 1, "kind": "elective"}])
    start = TODAY - timedelta(days=30)
    year = c.post("/api/years", json={"name": "2026/2027", "starts_on": start.isoformat(),
                                      "ends_on": (start + timedelta(days=300)).isoformat(), "is_current": True, "periods": [
        {"name": "Semester 1", "starts_on": (start + timedelta(days=5)).isoformat(), "ends_on": (start + timedelta(days=130)).isoformat()}]}).json()
    student = c.post("/api/students", json={"first_name": "Belyse", "last_name": "Ingabire", "programme_id": bit["id"],
                                            "email": EMAIL, "admitted_on": "2026-09-01"}).json()
    other = c.post("/api/students", json={"first_name": "Eric", "last_name": "Other", "programme_id": bit["id"],
                                          "email": "eric@example.rw", "admitted_on": "2026-09-01"}).json()
    fs = c.post("/api/fees/structures", json={"year_id": year["id"], "name": "Fees", "lines": [{"name": "Tuition", "amount": "1000000"}]}).json()
    c.post(f"/api/fees/structures/{fs['id']}/bill")
    return {"student": student, "other": other, "year": year, "period": year["periods"][0]["id"], "m1": m1, "m2": m2}


def as_student(kut, email=EMAIL):
    return client_for(kut, role="student", email=email, name="Belyse Ingabire", app_role="student")


def test_students_stay_in_their_portal(kut):
    c = client_for(kut)
    setup(c)
    s = as_student(kut)
    assert s.get("/api/me").status_code == 200 and s.get("/api/me").json()["app_role"] == "student"
    for path in ("/api/structure", "/api/students", "/api/fees/overview", "/api/marks/mine", "/api/admissions/intakes"):
        r = s.get(path)
        assert r.status_code == 403 and r.json()["detail"]["code"] == "students_portal_only", path
    me = s.get("/api/student/me").json()
    assert me["student"]["reg_number"].endswith("/00001") and me["account"]["balance"] == "1000000.00"
    assert me["invoices"][0]["total"] == "1000000.00" and me["self_registration"] is False
    # Staff do not use the portal; a student account without a record finds nothing.
    assert client_for(kut, role="member", email="lecturer@example.rw", name="L").get("/api/student/me").status_code == 403
    assert as_student(kut, "nobody@example.rw").get("/api/student/me").json()["detail"]["code"] == "no_student_record"


def test_student_reports_a_payment_finance_confirms(kut, outbox):
    c = client_for(kut)
    w = setup(c)
    s = as_student(kut)
    pay = {"amount": "500000", "method": "mobile_money", "reference": "MP998877", "paid_on": TODAY.isoformat()}
    r = s.post("/api/student/payments", json=pay)
    assert r.status_code == 201, r.text
    p = r.json()
    assert p["status"] == "pending"
    assert s.post("/api/student/payments", json=pay).json()["detail"]["code"] == "duplicate_reference"
    late = s.post("/api/student/payments", json={**pay, "reference": "MP1", "paid_on": (TODAY + timedelta(days=2)).isoformat()})
    assert late.json()["detail"]["code"] == "paid_on_invalid"
    slip = s.put(f"/api/student/payments/{p['id']}/slip", content=b"\x89PNG\r\n\x1a\n0000", headers={"X-File-Name": "momo.png"})
    assert slip.json()["has_slip"] is True
    assert s.get(f"/api/student/payments/{p['id']}/receipt").status_code == 404  # not confirmed yet
    pending = c.get("/api/fees/payments", params={"status": "pending"}).json()["items"]
    assert pending[0]["recorded_by"].endswith("(student)")
    c.post(f"/api/fees/payments/{p['id']}/confirm")
    assert outbox[-1]["To"] == EMAIL and "received" in outbox[-1]["Subject"]
    receipt = s.get(f"/api/student/payments/{p['id']}/receipt").json()
    assert receipt["payment"]["receipt_number"].startswith("RCT-") and receipt["balance"] == "500000.00"
    me = s.get("/api/student/me").json()
    assert me["account"]["cleared"] is True and me["payments"][0]["status"] == "confirmed"
    # Another student's payment stays hidden.
    other = c.post("/api/fees/payments", json={"student_id": w["other"]["id"], "amount": "100", "method": "cash", "paid_on": TODAY.isoformat()}).json()
    c.post(f"/api/fees/payments/{other['id']}/confirm")
    assert s.get(f"/api/student/payments/{other['id']}/receipt").status_code == 404
    # A rejected one says why.
    bad = s.post("/api/student/payments", json={**pay, "reference": "MP-WRONG"}).json()
    c.post(f"/api/fees/payments/{bad['id']}/reject", json={"note": "Not on the Mobile Money account"})
    assert "not confirmed" in outbox[-1]["Subject"]
    assert any(x["note"] == "Not on the Mobile Money account" for x in s.get("/api/student/me").json()["payments"])


def test_self_registration_and_results(kut):
    c = client_for(kut)
    w = setup(c)
    s = as_student(kut)
    view = s.get("/api/student/registration").json()
    assert view["self_registration"] is False and [m["code"] for m in view["periods"][0]["modules"]] == ["CS101", "CS102"]
    assert s.put(f"/api/student/registration/{w['period']}", json={}).json()["detail"]["code"] == "self_registration_off"
    c.put("/api/students/settings/portal", json={"portal_enabled": True, "self_registration": True})
    assert s.put(f"/api/student/registration/{w['period']}", json={}).json()["detail"]["code"] == "not_cleared"
    p = c.post("/api/fees/payments", json={"student_id": w["student"]["id"], "amount": "500000", "method": "cash", "paid_on": TODAY.isoformat()}).json()
    c.post(f"/api/fees/payments/{p['id']}/confirm")
    done = s.put(f"/api/student/registration/{w['period']}", json={"electives": [w["m2"]["id"]]}).json()
    assert done["periods"][0]["registration"]["status"] == "registered"
    assert set(done["periods"][0]["registration"]["modules"]) == {w["m1"]["id"], w["m2"]["id"]}
    reg = c.get(f"/api/registration/{w['period']}/students/{w['student']['id']}").json()["registration"]
    assert reg["user_name"].endswith("(student)")
    assert s.get("/api/student/results").json()["periods"] == []
    url = f"/api/marks/{w['period']}/modules/{w['m1']['id']}"
    c.put(url, json={"marks": [{"student_id": w["student"]["id"], "parts": {"Coursework": 70, "Final exam": 80}}]})
    for step in ("submit", "approve", "publish"):
        c.post(f"{url}/{step}")
    res = s.get("/api/student/results").json()
    assert res["periods"][0]["modules"][0]["mark"] == "76.0"
    # Portal turned off: students are kept out.
    c.put("/api/students/settings/portal", json={"portal_enabled": False, "self_registration": False})
    assert s.get("/api/student/me").status_code == 403


def test_registrar_gives_accounts(kut, monkeypatch):
    c = client_for(kut)
    w = setup(c)
    asked = []

    def fake_give(student):
        asked.append(student.email)
        student.account_status = "invited"
        return "invited"

    monkeypatch.setattr(accounts, "available", lambda: True)
    monkeypatch.setattr(accounts, "give", fake_give)
    removed = []
    monkeypatch.setattr(accounts, "remove", lambda st: removed.append(st.email) or True)
    one = c.post(f"/api/students/{w['student']['id']}/account").json()
    assert one["account_status"] == "invited" and asked == [EMAIL]
    everyone = c.post("/api/students/accounts/all").json()
    assert everyone == {"done": 1, "failed": 0, "left": 0} and asked[-1] == "eric@example.rw"
    settings = c.get("/api/students/settings/portal").json()
    assert settings["accounts"] == 2 and settings["without_account"] == 0
    st = c.get(f"/api/students/{w['other']['id']}").json()
    body = {k: st[k] for k in ("first_name", "last_name", "programme_id", "email")} | {"status": "withdrawn"}
    c.put(f"/api/students/{w['other']['id']}", json=body)
    assert removed == ["eric@example.rw"]


def test_no_accounts_without_the_platform_key(kut):
    c = client_for(kut)
    w = setup(c)
    r = c.post(f"/api/students/{w['student']['id']}/account")
    assert r.status_code == 503 and r.json()["detail"]["code"] == "accounts_unavailable"


def test_reports(kut):
    c = client_for(kut)
    w = setup(c)
    enrol = c.get("/api/reports/enrolment").json()
    assert enrol["rows"][0]["programme"] == "BIT" and enrol["rows"][0]["active"] == 2 and enrol["totals"]["total"] == 2
    csv = c.get("/api/reports/enrolment", params={"format": "csv"})
    assert csv.headers["content-type"].startswith("text/csv") and "programme,name,study_year" in csv.text
    p = c.post("/api/fees/payments", json={"student_id": w["student"]["id"], "amount": "250000", "method": "mobile_money",
                                           "reference": "MP1", "paid_on": TODAY.isoformat()}).json()
    c.post(f"/api/fees/payments/{p['id']}/confirm")
    pays = c.get("/api/reports/payments").json()
    assert pays["total"] == "250000.00" and pays["rows"][0]["mobile_money"] == "250000.00"
    assert c.get("/api/reports/pass-rates").json()["period"] is None
    assert c.get("/api/reports/applications").status_code == 404  # no intake yet


@pytest.fixture(autouse=True)
def _no_platform_key(monkeypatch):
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "internal_key", "")
