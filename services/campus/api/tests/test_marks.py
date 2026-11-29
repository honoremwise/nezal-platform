from datetime import date, timedelta

from .conftest import client_for, public_client, kigali_today

TODAY = kigali_today()
LECTURER = ("lecturer@example.rw", "Didier Lecturer")


def setup(c):
    """A BIT class of two, registered in semester 1 for two modules; a lecturer for one of them."""
    c.put("/api/fees/settings", json={"currency": "RWF", "clearance_percent": 0})
    scale = c.post("/api/grading-scales", json={"name": "Ours", "classify_by": "gpa", "bands": [
        {"min": 70, "grade": "A", "points": 4}, {"min": 60, "grade": "B", "points": 3}, {"min": 50, "grade": "C", "points": 2},
        {"min": 0, "grade": "F", "points": 0, "pass": False}],
        "classes": [{"min": 3.5, "name": "First class"}, {"min": 2.5, "name": "Second class"}, {"min": 2, "name": "Pass"}]}).json()
    school = c.post("/api/schools", json={"code": "SCI", "name": "Computing"}).json()
    dept = c.post("/api/departments", json={"code": "CS", "name": "Computer Science", "school_id": school["id"]}).json()
    bit = c.post("/api/programmes", json={"code": "BIT", "name": "BSc IT", "department_id": dept["id"], "level": "bachelor",
                                          "duration_years": 3, "credits_required": 360, "grading_scale_id": scale["id"]}).json()
    m1 = c.post("/api/modules", json={"code": "CS101", "title": "Programming", "department_id": dept["id"], "credits": 15}).json()
    m2 = c.post("/api/modules", json={"code": "MA101", "title": "Maths", "department_id": dept["id"], "credits": 10,
                                      "assessment": [{"name": "Exam", "weight": 100}]}).json()
    c.put(f"/api/programmes/{bit['id']}/curriculum", json=[{"module_id": m1["id"], "study_year": 1, "period_position": 1},
                                                           {"module_id": m2["id"], "study_year": 1, "period_position": 1}])
    start = TODAY - timedelta(days=60)
    year = c.post("/api/years", json={"name": "2026/2027", "starts_on": start.isoformat(),
                                      "ends_on": (start + timedelta(days=300)).isoformat(), "is_current": True, "periods": [
        {"name": "Semester 1", "starts_on": (start + timedelta(days=5)).isoformat(), "ends_on": (start + timedelta(days=130)).isoformat()}]}).json()
    period = year["periods"][0]["id"]
    students = [c.post("/api/students", json={"first_name": n, "last_name": "Test", "programme_id": bit["id"],
                                              "email": f"{n.lower()}@example.rw", "admitted_on": "2026-09-01"}).json()
                for n in ("Aline", "Eric")]
    assert c.post(f"/api/registration/{period}/bulk", json={"programme_id": bit["id"], "study_year": 1}).json()["registered"] == 2
    c.post(f"/api/marks/{period}/teaching", json={"module_id": m1["id"], "lecturer_email": LECTURER[0], "lecturer_name": LECTURER[1]})
    return {"period": period, "m1": m1, "m2": m2, "students": students, "bit": bit}


def test_lecturer_enters_submits_registrar_approves_publishes(kut):
    c = client_for(kut)
    w = setup(c)
    lecturer = client_for(kut, role="member", email=LECTURER[0], name=LECTURER[1])
    mine = lecturer.get("/api/marks/mine").json()
    assert [(m["code"], m["students"], m["status"]) for m in mine] == [("CS101", 2, "draft")]
    url = f"/api/marks/{w['period']}/modules/{w['m1']['id']}"
    other = f"/api/marks/{w['period']}/modules/{w['m2']['id']}"
    assert lecturer.get(other).status_code == 404  # not their module
    sheet = lecturer.get(url).json()
    assert [p["name"] for p in sheet["parts"]] == ["Coursework", "Final exam"] and len(sheet["students"]) == 2
    aline, eric = w["students"]
    saved = lecturer.put(url, json={"marks": [{"student_id": aline["id"], "parts": {"Coursework": 80, "Final exam": 66.5}},
                                              {"student_id": eric["id"], "parts": {"Coursework": 40}}]})
    assert saved.status_code == 200, saved.text
    rows = {r["name"]: r for r in saved.json()["students"]}
    assert rows["Aline Test"]["mark"] == "71.9" and rows["Aline Test"]["grade"] == "A"
    assert rows["Eric Test"]["mark"] is None and rows["Eric Test"]["grade"] is None
    bad = lecturer.put(url, json={"marks": [{"student_id": aline["id"], "parts": {"Coursework": 101}}]})
    assert bad.json()["detail"]["code"] == "mark_invalid"
    assert lecturer.put(url, json={"marks": [{"student_id": aline["id"], "parts": {"Viva": 50}}]}).json()["detail"]["code"] == "unknown_part"
    assert lecturer.post(f"{url}/submit").json()["detail"]["code"] == "marks_missing"
    lecturer.put(url, json={"marks": [{"student_id": eric["id"], "absent": True}]})
    submitted = lecturer.post(f"{url}/submit").json()
    assert submitted["sheet"]["status"] == "submitted" and submitted["editable"] is False
    assert lecturer.put(url, json={"marks": []}).json()["detail"]["code"] == "sheet_locked"
    assert lecturer.post(f"{url}/approve").status_code == 403

    # The registrar's office returns it with a note; the lecturer fixes it and submits again.
    returned = c.post(f"{url}/return", json={"note": "Check Eric's coursework"}).json()
    assert returned["sheet"]["status"] == "draft" and returned["sheet"]["note"] == "Check Eric's coursework"
    lecturer.put(url, json={"marks": [{"student_id": eric["id"], "parts": {"Coursework": 40, "Final exam": 45}}]})
    lecturer.post(f"{url}/submit")
    assert c.post(f"{url}/publish").json()["detail"]["code"] == "sheet_wrong_state"
    assert c.post(f"{url}/approve").json()["sheet"]["status"] == "approved"
    # Nothing counts before publishing.
    assert c.get(f"/api/marks/students/{aline['id']}/results").json()["results"]["periods"] == []
    assert c.post(f"{url}/publish").json()["sheet"]["status"] == "published"
    sheets = c.get(f"/api/marks/{w['period']}/sheets").json()["modules"]
    assert {(m["code"], m["sheet"]["status"], m["entered"]) for m in sheets} == {("CS101", "published", 2), ("MA101", "draft", 0)}
    assert lecturer.get("/api/marks/mine").json()[0]["status"] == "published"


def test_results_gpa_class_and_transcript(kut):
    c = client_for(kut)
    w = setup(c)
    aline, eric = w["students"]
    for module, marks in ((w["m1"], {"Coursework": 75, "Final exam": 72}), (w["m2"], {"Exam": 55})):
        url = f"/api/marks/{w['period']}/modules/{module['id']}"
        c.put(url, json={"marks": [{"student_id": aline["id"], "parts": marks},
                                   {"student_id": eric["id"], "parts": {k: 30 for k in marks}}]})
        c.post(f"{url}/submit")
        c.post(f"{url}/approve")
        c.post(f"{url}/publish")
    res = c.get(f"/api/marks/students/{aline['id']}/results").json()["results"]
    # CS101 73.2 A (4 x 15), MA101 55 C (2 x 10): GPA 3.20, second class; all 25 credits earned.
    assert res["gpa"] == "3.20" and res["class"] == "Second class" and res["credits_earned"] == 25
    assert res["periods"][0]["modules"][0]["mark"] == "73.2"
    weak = c.get(f"/api/marks/students/{eric['id']}/results").json()["results"]
    assert weak["gpa"] == "0.00" and weak["credits_earned"] == 0 and weak["class"] is None
    issued = c.post(f"/api/marks/students/{aline['id']}/transcripts")
    assert issued.status_code == 201, issued.text
    t = issued.json()
    assert len(t["code"]) == 14 and t["results"]["gpa"] == "3.20" and t["programme_code"] == "BIT"
    v = public_client(kut).get(f"/api/public/verify/{t['code'].lower()}").json()
    assert v["valid"] is True and v["name"] == "Aline Test" and v["gpa"] == "3.20"
    assert public_client(kut).get("/api/public/verify/AAAA-BBBB-CCCC").status_code == 404
    # What was issued stays as issued, even if marks change later; a transcript can be revoked.
    url = f"/api/marks/{w['period']}/modules/{w['m2']['id']}"
    c.post(f"{url}/return", json={"note": "Re-mark"})
    assert c.get(f"/api/marks/transcripts/{t['id']}").json()["results"]["gpa"] == "3.20"
    assert c.get(f"/api/marks/students/{aline['id']}/results").json()["results"]["gpa"] == "4.00"
    c.post(f"/api/marks/transcripts/{t['id']}/revoke")
    assert public_client(kut).get(f"/api/public/verify/{t['code']}").json()["valid"] is False
    assert c.post(f"/api/marks/students/{w['students'][1]['id']}/transcripts").status_code == 201


def test_no_results_no_transcript_and_universities_apart(kut, inema):
    c = client_for(kut)
    w = setup(c)
    assert c.post(f"/api/marks/students/{w['students'][0]['id']}/transcripts").json()["detail"]["code"] == "no_results"
    other = client_for(inema, email="owner@inema.rw")
    assert other.get(f"/api/marks/{w['period']}/sheets").status_code == 404
    assert other.get(f"/api/marks/students/{w['students'][0]['id']}/results").status_code == 404
    staff = client_for(kut, role="member", email="someone@example.rw", name="Someone")
    assert staff.get("/api/marks/mine").json() == []
    assert staff.get(f"/api/marks/{w['period']}/modules/{w['m1']['id']}").status_code == 404
    assert staff.get(f"/api/marks/{w['period']}/sheets").status_code == 403


def test_demo_marks():
    from sqlalchemy import func, select

    from app import demo
    from app.db import tenant_session
    from app.models import MarkSheet, Teaching

    demo.seed(date(2026, 11, 29))
    with tenant_session(demo.org_id()) as db:
        assert db.scalar(select(func.count()).select_from(Teaching)) == 3
        assert {s.status for s in db.scalars(select(MarkSheet))} <= {"published", "submitted", "draft"}


def test_changing_weights_updates_sheets_still_being_filled_in(kut):
    c = client_for(kut)
    w = setup(c)
    lecturer = client_for(kut, role="member", email=LECTURER[0], name=LECTURER[1])
    url = f"/api/marks/{w['period']}/modules/{w['m1']['id']}"
    aline, _ = w["students"]
    lecturer.put(url, json={"marks": [{"student_id": aline["id"], "parts": {"Coursework": 80, "Final exam": 60}}]})
    m = w["m1"]
    half = [{"name": "Coursework", "weight": 50}, {"name": "Final exam", "weight": 50}]
    saved = c.put(f"/api/modules/{m['id']}", json={"code": m["code"], "title": m["title"], "department_id": m["department_id"],
                                                     "credits": m["credits"], "assessment": half})
    assert saved.status_code == 200, saved.text
    sheet = lecturer.get(url).json()
    assert [p["weight"] for p in sheet["parts"]] == [50, 50]
    row = next(r for r in sheet["students"] if r["name"] == "Aline Test")
    assert row["mark"] == "70.0" and row["grade"] == "A"  # was 68.0 (B) at 40/60



def test_a_band_without_pass_is_a_pass():
    from app.demo import EXAMPLE_BANDS
    from app.routes.structure import scale_out
    from app.models import GradingScale
    old = GradingScale(name="Old", bands=[{"min": 50, "grade": "P", "points": 1}, {"min": 0, "grade": "F", "points": 0, "pass": False}],
                       classify_by="gpa", classes=[], is_default=False)
    assert [b["pass"] for b in scale_out(old)["bands"]] == [True, False]
    assert all("pass" in b for b in EXAMPLE_BANDS)
