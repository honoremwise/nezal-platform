from datetime import date, timedelta

from .conftest import client_for, kigali_today

TODAY = kigali_today()
HEAD = ("head@example.rw", "Jeanne Head")
DEAN = ("dean@example.rw", "Emmanuel Dean")
LECTURER = ("lecturer@example.rw", "Didier Lecturer")


def setup(c, duration=1, dean=True, head=True, credits_required=25):
    """One-year diploma, two modules in semester 1, two students registered; a head and a dean when asked."""
    c.put("/api/fees/settings", json={"currency": "RWF", "clearance_percent": 0})
    c.post("/api/grading-scales", json={"name": "Ours", "classify_by": "gpa", "bands": [
        {"min": 70, "grade": "A", "points": 4}, {"min": 50, "grade": "C", "points": 2}, {"min": 0, "grade": "F", "points": 0, "pass": False}],
        "classes": [{"min": 3.5, "name": "Distinction"}, {"min": 2, "name": "Pass"}]})
    school = c.post("/api/schools", json={"code": "SCI", "name": "Computing", **({"dean_email": DEAN[0], "dean_name": DEAN[1]} if dean else {})}).json()
    dept = c.post("/api/departments", json={"code": "CS", "name": "CS", "school_id": school["id"],
                                            **({"head_email": HEAD[0], "head_name": HEAD[1]} if head else {})}).json()
    prog = c.post("/api/programmes", json={"code": "DIT", "name": "Diploma IT", "department_id": dept["id"], "level": "diploma",
                                           "duration_years": duration, "credits_required": credits_required}).json()
    m1 = c.post("/api/modules", json={"code": "CS101", "title": "Programming", "department_id": dept["id"], "credits": 15,
                                      "assessment": [{"name": "Exam", "weight": 100}]}).json()
    m2 = c.post("/api/modules", json={"code": "CS102", "title": "Web", "department_id": dept["id"], "credits": 10,
                                      "assessment": [{"name": "Exam", "weight": 100}]}).json()
    lines = [{"module_id": m["id"], "study_year": y, "period_position": 1} for y in range(1, duration + 1) for m in (m1, m2)][:2]
    c.put(f"/api/programmes/{prog['id']}/curriculum", json=lines)
    start = TODAY - timedelta(days=200)
    year = c.post("/api/years", json={"name": "2026/2027", "starts_on": start.isoformat(), "ends_on": (start + timedelta(days=300)).isoformat(),
                                      "is_current": True, "periods": [{"name": "Semester 1", "starts_on": (start + timedelta(days=5)).isoformat(),
                                                                       "ends_on": (start + timedelta(days=250)).isoformat()}]}).json()
    period = year["periods"][0]["id"]
    students = [c.post("/api/students", json={"first_name": n, "last_name": "Test", "programme_id": prog["id"], "email": f"{n.lower()}@example.rw",
                                              "admitted_on": "2026-09-01"}).json() for n in ("Aline", "Eric")]
    c.post(f"/api/registration/{period}/bulk", json={"programme_id": prog["id"], "study_year": 1})
    c.post(f"/api/marks/{period}/teaching", json={"module_id": m1["id"], "lecturer_email": LECTURER[0], "lecturer_name": LECTURER[1]})
    return {"period": period, "year": year, "m1": m1, "m2": m2, "students": students, "prog": prog, "dept": dept}


def publish(c, period, module, marks: dict, kind="normal"):
    url = f"/api/marks/{period}/modules/{module}"
    q = {"kind": kind}
    c.put(url, params=q, json={"marks": [{"student_id": sid, "parts": {"Resit" if kind == "resit" else "Exam": v}} for sid, v in marks.items()]})
    for step in ("submit", "approve", "approve", "publish"):
        r = c.post(f"{url}/{step}", params=q)
        if r.json().get("sheet", {}).get("status") == "approved" and step == "approve":
            pass
    return c.get(url, params=q).json()


def test_head_then_dean_then_registrar(kut):
    c = client_for(kut)
    w = setup(c)
    lecturer = client_for(kut, role="member", email=LECTURER[0], name=LECTURER[1])
    head = client_for(kut, role="member", email=HEAD[0], name=HEAD[1])
    dean = client_for(kut, role="member", email=DEAN[0], name=DEAN[1])
    url = f"/api/marks/{w['period']}/modules/{w['m1']['id']}"
    aline, eric = w["students"]
    lecturer.put(url, json={"marks": [{"student_id": aline["id"], "parts": {"Exam": 80}}, {"student_id": eric["id"], "parts": {"Exam": 40}}]})
    assert lecturer.post(f"{url}/submit").json()["sheet"]["status"] == "submitted"
    assert dean.post(f"{url}/approve").json()["detail"]["code"] == "not_your_step"  # the head first
    assert head.get("/api/marks/approvals").json()["sheets"][0]["code"] == "CS101"
    assert dean.get("/api/marks/approvals").json()["sheets"] == []
    checked = head.post(f"{url}/approve").json()
    assert checked["sheet"]["status"] == "checked" and checked["sheet"]["checked_by"] == HEAD[1]
    assert head.post(f"{url}/approve").json()["detail"]["code"] == "not_your_step"
    assert dean.get("/api/marks/approvals").json()["sheets"][0]["status"] == "checked"
    # The dean sends it back; it goes round again.
    back = dean.post(f"{url}/return", json={"note": "Eric's exam was re-marked"}).json()
    assert back["sheet"]["status"] == "draft" and back["sheet"]["note"] == "Eric's exam was re-marked"
    lecturer.post(f"{url}/submit")
    head.post(f"{url}/approve")
    assert dean.post(f"{url}/approve").json()["sheet"]["status"] == "approved"
    assert dean.post(f"{url}/publish").status_code == 403  # publishing is the registrar's office's
    assert c.post(f"{url}/publish").json()["sheet"]["status"] == "published"
    # Heads and deans see only what is theirs; others nothing.
    other = client_for(kut, role="member", email="someone@example.rw", name="Someone")
    assert other.get(url).status_code == 404 and other.get("/api/marks/approvals").json() == {
        "is_head": False, "is_dean": False, "sheets": [], "registrations": []}


def test_steps_with_nobody_named_are_skipped(kut):
    c = client_for(kut)
    w = setup(c, head=False)
    dean = client_for(kut, role="member", email=DEAN[0], name=DEAN[1])
    url = f"/api/marks/{w['period']}/modules/{w['m2']['id']}"
    c.put(url, json={"marks": [{"student_id": s["id"], "parts": {"Exam": 60}} for s in w["students"]]})
    c.post(f"{url}/submit")
    assert dean.post(f"{url}/approve").json()["sheet"]["status"] == "approved"  # no head: the dean approves at once


def test_resit_replaces_and_caps(kut):
    c = client_for(kut)
    w = setup(c, dean=False, head=False)
    aline, eric = w["students"]
    publish(c, w["period"], w["m1"]["id"], {aline["id"]: 80, eric["id"]: 30})
    resit_url = f"/api/marks/{w['period']}/modules/{w['m1']['id']}/resit"
    opened = c.post(resit_url)
    assert opened.status_code == 201, opened.text
    assert [s["name"] for s in opened.json()["students"]] == ["Eric Test"] and opened.json()["parts"][0]["name"] == "Resit"
    assert c.post(resit_url).status_code == 409
    sheet = publish(c, w["period"], w["m1"]["id"], {eric["id"]: 85}, kind="resit")
    assert sheet["students"][0]["mark"] == "50.0" and sheet["students"][0]["grade"] == "C"  # capped at the lowest pass
    res = c.get(f"/api/marks/students/{eric['id']}/results").json()["results"]
    cs101 = res["periods"][0]["modules"][0]
    assert cs101["mark"] == "50.0" and cs101["resit"] is True and cs101["passed"] is True
    # The first sheet cannot be reopened while its resit exists.
    url = f"/api/marks/{w['period']}/modules/{w['m1']['id']}"
    assert c.post(f"{url}/return", json={"note": "x"}).json()["detail"]["code"] == "resit_exists"


def test_moving_up_and_graduating(kut):
    c = client_for(kut)
    w = setup(c, duration=2, head=False, dean=False, credits_required=25)
    aline, eric = w["students"]
    publish(c, w["period"], w["m1"]["id"], {aline["id"]: 80, eric["id"]: 30})
    publish(c, w["period"], w["m2"]["id"], {aline["id"]: 75, eric["id"]: 60})
    y = w["year"]["id"]
    rows = {r["name"]: r for r in c.get(f"/api/academic/progression/{y}").json()["students"]}
    assert rows["Aline Test"]["proposed"] == "progress" and rows["Aline Test"]["credits_earned"] == 25
    assert rows["Eric Test"]["proposed"] == "repeat" and rows["Eric Test"]["failed"] == ["CS101"]
    # The university may let students move up with 40% of the year's credits.
    c.put("/api/academic/settings", json={"progression_percent": 40, "resit_cap": True})
    again = {r["name"]: r for r in c.get(f"/api/academic/progression/{y}").json()["students"]}
    assert again["Eric Test"]["proposed"] == "progress"
    applied = c.post(f"/api/academic/progression/{y}", json={"decisions": [
        {"student_id": aline["id"], "decision": "progress"}, {"student_id": eric["id"], "decision": "repeat"}]}).json()
    assert applied["applied"] == {"progress": 1, "repeat": 1, "complete": 0}
    assert c.get(f"/api/students/{aline['id']}").json()["study_year"] == 2
    # Deciding again undoes the earlier decision first.
    c.post(f"/api/academic/progression/{y}", json={"decisions": [{"student_id": aline["id"], "decision": "repeat"}]})
    assert c.get(f"/api/students/{aline['id']}").json()["study_year"] == 1
    c.post(f"/api/academic/progression/{y}", json={"decisions": [{"student_id": aline["id"], "decision": "progress"}]})
    # Aline is in her final year with the credits; Eric is not.
    cands = c.get("/api/academic/graduation/candidates").json()["students"]
    assert [(s["name"], s["eligible"]) for s in cands] == [("Aline Test", True)]
    done = c.post("/api/academic/graduation", json={"list_name": "Graduation 2027", "graduated_on": TODAY.isoformat(),
                                                    "student_ids": [aline["id"], eric["id"]]}).json()
    assert done["graduated"] == 1 and done["refused"][0]["reasons"] == ["not_final_year", "credits_short", "modules_to_pass"]
    assert c.get(f"/api/students/{aline['id']}").json()["status"] == "graduated"
    listed = c.get("/api/academic/graduation").json()
    assert listed["lists"][0]["name"] == "Graduation 2027" and listed["graduates"][0]["class"] == "Distinction"
    csv = c.get("/api/academic/graduation", params={"format": "csv"})
    assert "reg_number,name,programme" in csv.text


def test_registration_waits_for_the_head(kut):
    c = client_for(kut)
    w = setup(c)
    c.put("/api/students/settings/portal", json={"portal_enabled": True, "self_registration": True})
    c.put("/api/academic/settings", json={"registration_approval": True})
    eric = w["students"][1]
    c.post(f"/api/registration/{w['period']}/students/{eric['id']}/cancel")
    student = client_for(kut, role="student", email="eric@example.rw", name="Eric Test", app_role="student")
    asked = student.put(f"/api/student/registration/{w['period']}", json={}).json()
    assert asked["periods"][0]["registration"]["status"] == "requested"
    head = client_for(kut, role="member", email=HEAD[0], name=HEAD[1])
    req = head.get("/api/marks/approvals").json()["registrations"]
    assert [r["student"] for r in req] == ["Eric Test"]
    base = f"/api/registration/{w['period']}/students/{eric['id']}"
    assert client_for(kut, role="member", email="x@example.rw", name="X").post(f"{base}/approve").status_code == 404
    assert head.post(f"{base}/approve").json() == {"status": "registered"}
    assert head.post(f"{base}/approve").json()["detail"]["code"] == "not_requested"


def test_transcript_requests(kut, outbox):
    c = client_for(kut)
    w = setup(c, head=False, dean=False)
    aline = w["students"][0]
    student = client_for(kut, role="student", email="aline@example.rw", name="Aline Test", app_role="student")
    assert student.post("/api/student/transcript-requests", json={"purpose": "Job application"}).json()["detail"]["code"] == "no_results"
    publish(c, w["period"], w["m1"]["id"], {aline["id"]: 80, w["students"][1]["id"]: 60})
    c.put("/api/academic/settings", json={"transcript_fee": "5000"})
    asked = student.post("/api/student/transcript-requests", json={"purpose": "Job application", "copies": 2})
    assert asked.status_code == 201, asked.text
    assert asked.json()["fee"] == "10000.00"
    assert student.post("/api/student/transcript-requests", json={"purpose": "Again"}).json()["detail"]["code"] == "request_open"
    assert c.get(f"/api/fees/students/{aline['id']}").json()["account"]["charges"] == "10000.00"
    req = c.get("/api/academic/transcript-requests").json()
    assert [r["purpose"] for r in req] == ["Job application"]
    issued = c.post(f"/api/academic/transcript-requests/{req[0]['id']}/issue").json()
    assert issued["status"] == "issued" and issued["transcript_id"]
    assert "official transcript is ready" in outbox[-1]["Subject"]
    mine = student.get("/api/student/transcript-requests").json()["requests"][0]
    assert mine["status"] == "issued" and len(mine["transcript"]["code"]) == 14
    assert student.get(f"/api/student/transcripts/{mine['transcript']['id']}").json()["name"] == "Aline Test"
    # Declined: told why, the fee is waived.
    again = student.post("/api/student/transcript-requests", json={"purpose": "Scholarship"}).json()
    c.post(f"/api/academic/transcript-requests/{again['id']}/decline", json={"note": "Please collect the first one"})
    acc = c.get(f"/api/fees/students/{aline['id']}").json()["account"]
    assert acc["charges"] == "15000.00" and acc["credits"] == "5000.00"
    assert "declined" in outbox[-1].get_content()


def test_demo_heads_and_deans():
    from sqlalchemy import select

    from app import demo
    from app.db import tenant_session
    from app.models import Department, School

    demo.seed(date(2026, 11, 29))
    with tenant_session(demo.org_id()) as db:
        assert db.scalar(select(Department).where(Department.code == "CS")).head_email == "head@kigali-university.demo.rw"
        assert db.scalar(select(School).where(School.code == "SCI")).dean_email == "dean@kigali-university.demo.rw"


def test_second_resit_and_resit_fees(kut):
    c = client_for(kut)
    w = setup(c, dean=False, head=False)
    aline, eric = w["students"]
    c.put("/api/fees/settings", json={"currency": "RWF", "clearance_percent": 0, "resit_fee": "15000"})
    st = c.get("/api/academic/settings").json()
    assert st["max_resits"] == 1
    c.put("/api/academic/settings", json={**st, "max_resits": 2})
    publish(c, w["period"], w["m1"]["id"], {aline["id"]: 30, eric["id"]: 20})
    resit_url = f"/api/marks/{w['period']}/modules/{w['m1']['id']}/resit"
    first = c.post(resit_url).json()
    assert first["sheet"]["attempt"] == 1 and len(first["students"]) == 2
    # Each student of the resit is charged the resit fee once.
    acc = c.get(f"/api/fees/students/{eric['id']}").json()
    assert acc["account"]["charges"] == "15000.00"
    publish(c, w["period"], w["m1"]["id"], {aline["id"]: 60, eric["id"]: 40}, kind="resit")
    overview = {m["code"]: m for m in c.get(f"/api/marks/{w['period']}/sheets").json()["modules"]}
    assert overview["CS101"]["next_resit"] == 2 and overview["CS101"]["failed"] == 1
    second = c.post(resit_url).json()
    assert second["sheet"]["attempt"] == 2 and [s["name"] for s in second["students"]] == ["Eric Test"]
    assert c.get(f"/api/fees/students/{eric['id']}").json()["account"]["charges"] == "30000.00"
    assert c.get(f"/api/fees/students/{aline['id']}").json()["account"]["charges"] == "15000.00"
    # The first resit cannot be reopened while the second exists; the second, once published, counts.
    url = f"/api/marks/{w['period']}/modules/{w['m1']['id']}"
    publish(c, w["period"], w["m1"]["id"], {eric["id"]: 70}, kind="resit")
    res = c.get(f"/api/marks/students/{eric['id']}/results").json()["results"]
    cs101 = res["periods"][0]["modules"][0]
    assert cs101["attempt"] == 2 and cs101["passed"] is True and cs101["mark"] == "50.0"  # capped
    res = c.get(f"/api/marks/students/{aline['id']}/results").json()["results"]
    assert res["periods"][0]["modules"][0]["attempt"] == 1
    # No third resit: the university allows two.
    assert c.post(resit_url).json()["detail"]["code"] in ("no_more_resits", "nobody_failed")
    assert c.post(f"{url}/return", json={"note": "x"}, params={"kind": "resit"}).status_code == 200  # the latest can be reopened
