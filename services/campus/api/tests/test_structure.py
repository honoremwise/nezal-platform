from .conftest import client_for


def setup_department(c):
    school = c.post("/api/schools", json={"code": "sci", "name": "School of Computing"})
    assert school.status_code == 201, school.text
    assert school.json()["detail"]["code"] == "SCI"
    dept = c.post("/api/departments", json={"code": "CS", "name": "Computer Science", "school_id": school.json()["id"]})
    assert dept.status_code == 201, dept.text
    return dept.json()


def test_schools_departments_programmes_modules(kut):
    c = client_for(kut)
    dept = setup_department(c)
    assert c.post("/api/schools", json={"code": "SCI", "name": "Again"}).status_code == 409
    p = c.post("/api/programmes", json={"code": "BIT", "name": "BSc Information Technology", "department_id": dept["id"],
                                        "level": "bachelor", "duration_years": 4, "credits_required": 480})
    assert p.status_code == 201, p.text
    assert p.json()["school"] == "School of Computing" and p.json()["students"] == 0
    assert c.post("/api/programmes", json={"code": "X", "name": "X", "department_id": dept["id"], "level": "wizard",
                                           "duration_years": 3}).status_code == 422
    m = c.post("/api/modules", json={"code": "cs101", "title": "Programming", "department_id": dept["id"], "credits": 15})
    assert m.status_code == 201, m.text
    assert m.json()["detail"]["code"] == "CS101" and sum(x["weight"] for x in m.json()["assessment"]) == 100
    bad = c.post("/api/modules", json={"code": "CS102", "title": "Systems", "department_id": dept["id"], "credits": 15,
                                       "assessment": [{"name": "Exam", "weight": 70}]})
    assert bad.status_code == 422 and bad.json()["detail"]["code"] == "assessment_not_100"
    assert [x["code"] for x in c.get("/api/modules", params={"q": "prog"}).json()] == ["CS101"]
    tree = c.get("/api/structure").json()
    assert len(tree["schools"]) == 1 and len(tree["programmes"]) == 1 and "bachelor" in tree["levels"]


def test_curriculum(kut):
    c = client_for(kut)
    dept = setup_department(c)
    p = c.post("/api/programmes", json={"code": "DIT", "name": "Diploma in IT", "department_id": dept["id"],
                                        "level": "diploma", "duration_years": 2}).json()
    m1 = c.post("/api/modules", json={"code": "CS101", "title": "Programming", "department_id": dept["id"], "credits": 15}).json()
    m2 = c.post("/api/modules", json={"code": "CS201", "title": "Networks", "department_id": dept["id"], "credits": 10}).json()
    url = f"/api/programmes/{p['id']}/curriculum"
    saved = c.put(url, json=[{"module_id": m1["id"], "study_year": 1, "period_position": 1},
                             {"module_id": m2["id"], "study_year": 2, "period_position": 2, "kind": "elective"}])
    assert saved.status_code == 200, saved.text
    assert saved.json()["credits_core"] == 15 and [x["code"] for x in saved.json()["lines"]] == ["CS101", "CS201"]
    assert c.put(url, json=[{"module_id": m1["id"], "study_year": 3, "period_position": 1}]).json()["detail"]["code"] == "beyond_duration"
    assert c.put(url, json=[{"module_id": m1["id"], "study_year": 1, "period_position": 1}] * 2).json()["detail"]["code"] == "module_twice"
    again = c.put(url, json=[{"module_id": m2["id"], "study_year": 1, "period_position": 1}])
    assert [x["code"] for x in again.json()["lines"]] == ["CS201"]
    # The programme cannot get shorter than its curriculum.
    c.put(url, json=[{"module_id": m2["id"], "study_year": 2, "period_position": 1}])
    short = c.put(f"/api/programmes/{p['id']}", json={"code": "DIT", "name": "Diploma in IT", "department_id": dept["id"],
                                                      "level": "diploma", "duration_years": 1})
    assert short.status_code == 409 and short.json()["detail"]["code"] == "curriculum_beyond_duration"


def test_years_and_periods(kut):
    c = client_for(kut)
    year = {"name": "2026/2027", "starts_on": "2026-09-01", "ends_on": "2027-07-31", "is_current": True,
            "periods": [{"name": "Semester 1", "starts_on": "2026-09-07", "ends_on": "2027-01-22"},
                        {"name": "Semester 2", "starts_on": "2027-02-01", "ends_on": "2027-06-25"}]}
    first = c.post("/api/years", json=year)
    assert first.status_code == 201, first.text
    assert [p["position"] for p in first.json()["periods"]] == [1, 2]
    # Replacing the periods keeps the positions in order.
    year["periods"] = [{"name": "Term 1", "starts_on": "2026-09-07", "ends_on": "2026-12-11"},
                       {"name": "Term 2", "starts_on": "2027-01-04", "ends_on": "2027-03-26"},
                       {"name": "Term 3", "starts_on": "2027-04-12", "ends_on": "2027-07-02"}]
    changed = c.put(f"/api/years/{first.json()['id']}", json=year)
    assert changed.status_code == 200, changed.text
    assert [p["name"] for p in changed.json()["periods"]] == ["Term 1", "Term 2", "Term 3"]
    nxt = c.post("/api/years", json={"name": "2027/2028", "starts_on": "2027-09-01", "ends_on": "2028-07-31", "is_current": True})
    assert nxt.status_code == 201
    years = c.get("/api/years").json()
    assert [y["is_current"] for y in years] == [True, False]
    overlap = c.post("/api/years", json={"name": "Bad", "starts_on": "2028-09-01", "ends_on": "2029-07-31", "periods": [
        {"name": "A", "starts_on": "2028-09-01", "ends_on": "2029-01-31"}, {"name": "B", "starts_on": "2029-01-15", "ends_on": "2029-06-30"}]})
    assert overlap.status_code == 422 and overlap.json()["detail"]["code"] == "periods_overlap"
    outside = c.post("/api/years", json={"name": "Bad2", "starts_on": "2028-09-01", "ends_on": "2029-07-31", "periods": [
        {"name": "A", "starts_on": "2028-08-01", "ends_on": "2029-01-31"}]})
    assert outside.json()["detail"]["code"] == "period_outside_year"


def test_grading_scales(kut):
    c = client_for(kut)
    bands = [{"min": 70, "grade": "A", "points": 4}, {"min": 50, "grade": "B", "points": 3},
             {"min": 0, "grade": "F", "points": 0, "pass": False}]
    first = c.post("/api/grading-scales", json={"name": "Ours", "bands": bands, "classes": [{"min": 3.5, "name": "Distinction"}]})
    assert first.status_code == 201, first.text
    assert first.json()["is_default"] is True  # the first scale is the default
    assert c.post(f"/api/grading-scales/{first.json()['id']}/try", json={"mark": 69.96}).json()["grade"] == "A"
    assert c.post(f"/api/grading-scales/{first.json()['id']}/try", json={"mark": 49.9}).json()["grade"] == "F"
    no_zero = c.post("/api/grading-scales", json={"name": "Bad", "bands": [{"min": 40, "grade": "P"}]})
    assert no_zero.status_code == 422 and no_zero.json()["detail"]["code"] == "band_from_zero"
    second = c.post("/api/grading-scales", json={"name": "Other", "bands": bands, "is_default": True})
    assert second.json()["is_default"] is True
    scales = {s["name"]: s["is_default"] for s in c.get("/api/grading-scales").json()}
    assert scales == {"Ours": False, "Other": True}


def test_staff_read_but_do_not_change(kut):
    setup_department(client_for(kut))
    staff = client_for(kut, role="member", email="lecturer@example.rw", name="Lecturer")
    assert staff.get("/api/structure").status_code == 200
    assert staff.post("/api/schools", json={"code": "LAW", "name": "Law"}).status_code == 403
    made_manager = client_for(kut, role="member", email="registrar@example.rw", name="Registrar", app_role="manager")
    assert made_manager.post("/api/schools", json={"code": "LAW", "name": "Law"}).status_code == 201


def test_universities_do_not_see_each_other(kut, inema):
    setup_department(client_for(kut))
    other = client_for(inema, email="owner@inema.rw")
    assert other.get("/api/schools").json() == []
    mine = client_for(kut).get("/api/departments").json()[0]
    assert other.put(f"/api/departments/{mine['id']}", json={"code": "X", "name": "X", "school_id": mine["school_id"]}).status_code == 404
