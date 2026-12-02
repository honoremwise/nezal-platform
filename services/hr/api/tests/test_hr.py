"""Employees, contracts, leave, holidays, attendance and the dashboard."""

from datetime import date, timedelta

from app.routes.api import today
from app.routes.leave import easter, rwanda_holidays

from .conftest import client_for


def monday_after(d: date) -> date:
    return d + timedelta(days=(7 - d.weekday()) % 7 or 7)


def hire(c, first="Eric", last="Mugisha", **extra):
    data = {"first_name": first, "last_name": last, "hire_date": "2024-01-15", **extra}
    made = c.post("/api/employees", json=data)
    assert made.status_code == 201, made.text
    return made.json()


def test_employees_and_contracts(kasha, simba):
    c = client_for(kasha)
    sales = c.post("/api/departments", json={"name": "Sales"}).json()
    assert c.post("/api/departments", json={"name": "sales"}).json()["detail"]["code"] == "name_taken"
    eric = hire(c, department_id=sales["id"], national_id="1 1990 8 0012345 1 23", tin="123456789",
                email="Eric@Kasha.rw", gender="male", date_of_birth="1990-05-02")
    assert (eric["code"], eric["national_id"], eric["email"], eric["department"]) == (
        "EMP-0001", "1199080012345123", "eric@kasha.rw", "Sales")
    assert c.post("/api/employees", json={"first_name": "X", "last_name": "Y", "hire_date": "2024-01-01",
                                          "national_id": "1199080012345123"}).json()["detail"]["code"] == "national_id_taken"
    assert c.post("/api/employees", json={"first_name": "X", "last_name": "Y", "hire_date": "2024-01-01",
                                          "national_id": "123"}).json()["detail"]["code"] == "national_id_format"
    assert hire(c, "Aline", "Uwase")["code"] == "EMP-0002"

    first = c.post(f"/api/employees/{eric['id']}/contracts", json={
        "kind": "fixed_term", "start_date": "2024-01-15", "end_date": "2024-12-31", "gross_salary": 300000})
    assert first.status_code == 201, first.text
    assert c.post(f"/api/employees/{eric['id']}/contracts", json={
        "kind": "fixed_term", "start_date": "2025-01-01", "gross_salary": 1}).json()["detail"]["code"] == "end_date_required"
    raise_ = c.post(f"/api/employees/{eric['id']}/contracts", json={
        "kind": "permanent", "job_title": "Sales lead", "start_date": "2025-01-01", "gross_salary": 450000}).json()
    assert raise_["current"] is True
    contracts = c.get(f"/api/employees/{eric['id']}/contracts").json()
    assert [(x["kind"], x["end_date"]) for x in contracts] == [("permanent", None), ("fixed_term", "2024-12-31")]
    detail = c.get(f"/api/employees/{eric['id']}").json()
    assert detail["contract"]["gross_salary"] == 450000 and detail["job_title"] == "Sales lead"
    assert c.post(f"/api/employees/{eric['id']}/contracts", json={
        "kind": "permanent", "start_date": "2024-06-01", "gross_salary": 1}).json()["detail"]["code"] == "contract_overlaps"

    listed = c.get("/api/employees", params={"q": "sales lead"}).json()
    assert [e["full_name"] for e in listed] == ["Eric Mugisha"] and "national_id" not in listed[0]
    assert [d["employees"] for d in c.get("/api/departments").json()] == [1]

    gone = c.post(f"/api/employees/{eric['id']}/left", json={"left_on": "2026-06-30", "reason": "Resigned"}).json()
    assert gone["status"] == "left"
    assert c.get(f"/api/employees/{eric['id']}/contracts").json()[0]["end_date"] == "2026-06-30"
    assert [e["full_name"] for e in c.get("/api/employees").json()] == ["Aline Uwase"]

    # Other businesses and staff see nothing of it.
    assert client_for(simba).get("/api/employees").json() == []
    assert client_for(kasha, role="member").get("/api/employees").status_code == 403


def test_leave_requests_balances_and_holidays(kasha):
    c = client_for(kasha)
    c.put("/api/settings", json={"work_days": [1, 2, 3, 4, 5], "annual_leave_days": 18})
    eric = hire(c, email="eric@kasha.rw")
    annual = next(t for t in c.get("/api/leave/types").json() if t["is_annual"])
    year = today().year + 1
    start = monday_after(date(year, 3, 1))  # a Monday in March, no fixed holidays then
    assert c.post("/api/holidays", json={"day": str(start + timedelta(days=2)), "name": "Test holiday"}).status_code == 201
    assert c.get("/api/leave/days", params={"start": str(start), "end": str(start + timedelta(days=6))}).json() == {"days": 4}

    staff = client_for(kasha, role="member", email="Eric@kasha.rw")
    assert staff.get("/api/me").json()["employee_id"] == eric["id"]
    asked = staff.post("/api/leave/requests", json={"leave_type_id": annual["id"], "start_date": str(start),
                                                    "end_date": str(start + timedelta(days=6)), "reason": "Wedding"})
    assert asked.status_code == 201, asked.text
    assert (asked.json()["days"], asked.json()["status"]) == (4, "pending")
    overlap = staff.post("/api/leave/requests", json={"leave_type_id": annual["id"], "start_date": str(start),
                                                      "end_date": str(start)})
    assert overlap.json()["detail"]["code"] == "leave_overlaps"
    too_long = staff.post("/api/leave/requests", json={
        "leave_type_id": annual["id"], "start_date": str(start + timedelta(days=14)),
        "end_date": str(start + timedelta(days=14 + 7 * 4))})
    assert too_long.json()["detail"]["code"] == "not_enough_days"  # 4 pending + 20 > 18
    assert staff.post(f"/api/leave/requests/{asked.json()['id']}/approve", json={}).status_code == 403
    assert [r["employee"] for r in staff.get("/api/leave/requests").json()] == ["Eric Mugisha"]

    approved = c.post(f"/api/leave/requests/{asked.json()['id']}/approve", json={"note": "Enjoy"}).json()
    assert approved["status"] == "approved" and approved["decided_by"] == "Aline Uwase"
    balance = staff.get(f"/api/employees/{eric['id']}/leave", params={"year": year}).json()["balances"][0]
    assert (balance["entitled"], balance["taken"], balance["left"]) == (18, 4, 14)

    other = hire(c, "Aline", "Uwase")
    assert staff.get(f"/api/employees/{other['id']}/leave").status_code == 404  # not someone else's
    direct = c.post("/api/leave/requests", json={"employee_id": other["id"], "leave_type_id": annual["id"],
                                                 "start_date": str(start), "end_date": str(start), "approve": True})
    assert direct.json()["status"] == "approved"
    assert c.post(f"/api/leave/requests/{direct.json()['id']}/cancel", json={}).json()["status"] == "cancelled"

    assert easter(2026) == date(2026, 4, 5)
    days = dict(rwanda_holidays(2026))
    assert days[date(2026, 4, 3)] == "Good Friday" and days[date(2026, 8, 7)] == "Umuganura Day"
    assert c.post("/api/holidays/rwanda", params={"year": 2026}).json()["added"] == 13
    assert c.post("/api/holidays/rwanda", params={"year": 2026}).json()["added"] == 0


def test_attendance_sheet_and_month(kasha):
    c = client_for(kasha)
    eric = hire(c)
    aline = hire(c, "Aline", "Uwase")
    day = today()
    sheet = c.get("/api/attendance", params={"day": str(day)}).json()
    assert [r["name"] for r in sheet["rows"]] == ["Aline Uwase", "Eric Mugisha"] and sheet["rows"][0]["status"] is None
    saved = c.put("/api/attendance", json={"day": str(day), "rows": [
        {"employee_id": eric["id"], "status": "late", "check_in": "08:40", "check_out": "17:00", "note": "Traffic"},
        {"employee_id": aline["id"], "status": "present", "check_in": "07:55"}]})
    assert saved.status_code == 200, saved.text
    assert {r["name"]: (r["status"], r["check_in"]) for r in saved.json()["rows"]} == {
        "Eric Mugisha": ("late", "08:40"), "Aline Uwase": ("present", "07:55")}
    assert c.put("/api/attendance", json={"day": str(day + timedelta(days=1)), "rows": [
        {"employee_id": eric["id"], "status": "present"}]}).json()["detail"]["code"] == "future_day"
    assert c.put("/api/attendance", json={"day": str(day), "rows": [
        {"employee_id": eric["id"], "status": "present", "check_in": "09:00", "check_out": "08:00"}]}
    ).json()["detail"]["code"] == "times_in_order"
    month = c.get("/api/attendance/month", params={"month": day.strftime("%Y-%m")}).json()
    assert {r["name"]: (r["late"], r["present"]) for r in month["rows"]} == {"Aline Uwase": (0, 1), "Eric Mugisha": (1, 0)}
    assert client_for(kasha, role="member").get("/api/attendance").status_code == 403


def test_dashboard(kasha):
    c = client_for(kasha)
    sales = c.post("/api/departments", json={"name": "Sales"}).json()
    eric = hire(c, department_id=sales["id"])
    hire(c, "Aline", "Uwase")
    end = today() + timedelta(days=10)
    c.post(f"/api/employees/{eric['id']}/contracts", json={"kind": "fixed_term", "start_date": "2024-01-15",
                                                          "end_date": str(end), "gross_salary": 300000})
    d = c.get("/api/dashboard").json()
    assert d["headcount"] == 2 and d["monthly_payroll"] == 300000
    assert [x["name"] for x in d["without_contract"]] == ["Aline Uwase"]
    assert d["contracts_ending"] == [{"employee_id": eric["id"], "name": "Eric Mugisha", "end_date": str(end),
                                      "kind": "fixed_term"}]
    assert {x["department"]: x["employees"] for x in d["by_department"]} == {"Sales": 1, None: 1}
    assert client_for(kasha, role="member").get("/api/dashboard").status_code == 403


def test_departments_get_cost_centres_automatically(kasha):
    c = client_for(kasha)
    it = c.post("/api/departments", json={"name": "IT"}).json()
    management = c.post("/api/departments", json={"name": "Management"}).json()
    own = c.post("/api/departments", json={"name": "Shop", "cost_centre": "6100"}).json()
    team = c.post("/api/departments", json={"name": "Helpdesk", "parent_id": it["id"]}).json()  # uses IT's
    assert (it["cost_centre"], management["cost_centre"], own["cost_centre"], team["cost_centre"]) == (
        "CC-IT-001", "CC-MA-002", "6100", None)
    # One cleared by hand gets the next number when the missing ones are filled.
    c.patch(f"/api/departments/{it['id']}", json={"name": "IT", "cost_centre": None})
    filled = c.post("/api/departments/cost-centres").json()["filled"]
    assert filled == [{"name": "IT", "cost_centre": "CC-IT-003"}]
    assert client_for(kasha, role="member", email="eric@kasha.rw").post("/api/departments/cost-centres").status_code == 403
