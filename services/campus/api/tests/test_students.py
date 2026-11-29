from datetime import date

from .conftest import client_for, kigali_today


def programme(c, code="BIT", years=3):
    school = c.post("/api/schools", json={"code": "SCI", "name": "Computing"}).json()
    dept = c.post("/api/departments", json={"code": "CS", "name": "Computer Science", "school_id": school["id"]}).json()
    p = c.post("/api/programmes", json={"code": code, "name": "BSc IT", "department_id": dept["id"], "level": "bachelor",
                                        "duration_years": years})
    assert p.status_code == 201, p.text
    return p.json()


def student(p, **extra):
    return {"first_name": "Aline", "last_name": "Uwase", "programme_id": p["id"], "admitted_on": "2026-09-01", **extra}


def test_registration_numbers_follow_the_format(kut):
    c = client_for(kut)
    p = programme(c)
    first = c.post("/api/students", json=student(p, email="Aline@Example.rw"))
    assert first.status_code == 201, first.text
    assert first.json()["reg_number"] == "2026/00001" and first.json()["email"] == "aline@example.rw"
    assert first.json()["updated_by"] == "Aline Uwase"
    fmt = c.put("/api/students/settings/numbers", json={"reg_number_format": "KUT/{programme}/{year}/{seq:04d}"})
    assert fmt.status_code == 200, fmt.text
    assert fmt.json()["example"].startswith("KUT/BIT/")
    second = c.post("/api/students", json=student(p, first_name="Eric"))
    assert second.json()["reg_number"] == "KUT/BIT/2026/0002"
    for bad, code in [("KUT/{year}", "format_needs_seq"), ("{seq}/{name}", "format_unknown_field"), ("{seq:zz}", "format_invalid")]:
        r = c.put("/api/students/settings/numbers", json={"reg_number_format": bad})
        assert r.status_code == 422 and r.json()["detail"]["code"] == code
    # A number typed in by hand is kept; one already taken is refused, and the format skips over it.
    c.put("/api/students/settings/numbers", json={"reg_number_format": "{year}/{seq:05d}"})
    own = c.post("/api/students", json=student(p, reg_number="2026/00003"))
    assert own.json()["reg_number"] == "2026/00003"
    assert c.post("/api/students", json=student(p, reg_number="2026/00003")).status_code == 409
    assert c.post("/api/students", json=student(p)).json()["reg_number"] == "2026/00004"


def test_records_list_and_update(kut):
    c = client_for(kut)
    p = programme(c)
    made = c.post("/api/students", json=student(p, phone="+250 788 000 111", sponsor="government")).json()
    c.post("/api/students", json=student(p, first_name="Eric", last_name="Mugisha", study_year=2))
    assert c.post("/api/students", json=student(p, study_year=4)).json()["detail"]["code"] == "beyond_duration"
    listed = c.get("/api/students", params={"q": "mugi"}).json()
    assert listed["total"] == 1 and listed["items"][0]["first_name"] == "Eric"
    assert c.get("/api/students", params={"study_year": 1}).json()["total"] == 1
    changed = c.put(f"/api/students/{made['id']}", json=student(p, status="deferred", guardian_name="Jeanne Uwase"))
    assert changed.status_code == 200, changed.text
    assert changed.json()["status"] == "deferred" and changed.json()["reg_number"] == made["reg_number"]
    assert c.get("/api/students").json()["total"] == 1  # active only by default
    assert c.get("/api/students", params={"status": "all"}).json()["total"] == 2
    assert c.get(f"/api/students/{made['id']}").json()["guardian_name"] == "Jeanne Uwase"


def test_import_checks_every_row_first(kut):
    c = client_for(kut)
    programme(c, "BIT")
    rows = ("first_name,last_name,programme_code,gender,study_year,email,reg_number\n"
            "Divine,Ineza,bit,F,1,divine@example.rw,\n"
            "Samuel,Shema,BIT,m,2,,2025/00077\n")
    checked = c.post("/api/students/import", params={"check_only": True}, content=rows, headers={"Content-Type": "text/plain"})
    assert checked.status_code == 200, checked.text
    assert checked.json() == {"saved": 0, "ready": 2, "problems": []}
    bad = rows + "Moise,Gatete,LAW,,1,,\nEsther,Mutesi,BIT,,9,,\nYves,Manzi,BIT,,1,not-an-email,\n"
    refused = c.post("/api/students/import", content=bad, headers={"Content-Type": "text/plain"}).json()
    assert refused["saved"] == 0
    assert [(p["row"], p["field"]) for p in refused["problems"]] == [(4, "programme_code"), (5, "study_year"), (6, "email")]
    assert c.get("/api/students").json()["total"] == 0
    saved = c.post("/api/students/import", content=rows, headers={"Content-Type": "text/plain"}).json()
    assert saved["saved"] == 2
    people = {s["first_name"]: s for s in c.get("/api/students").json()["items"]}
    assert people["Divine"]["gender"] == "female" and people["Samuel"]["reg_number"] == "2025/00077"
    assert people["Divine"]["reg_number"] == f"{kigali_today().year}/00001"
    again = c.post("/api/students/import", content=rows, headers={"Content-Type": "text/plain"}).json()
    assert again["problems"] == [{"row": 3, "field": "reg_number", "code": "reg_number_taken"}]
    missing = c.post("/api/students/import", content="name,phone\nA,1\n", headers={"Content-Type": "text/plain"})
    assert missing.status_code == 422 and missing.json()["detail"]["code"] == "import_columns"


def test_only_managers_see_students(kut):
    c = client_for(kut)
    p = programme(c)
    made = c.post("/api/students", json=student(p)).json()
    staff = client_for(kut, role="member", email="lecturer@example.rw", name="Lecturer")
    assert staff.get("/api/students").status_code == 403
    assert staff.get(f"/api/students/{made['id']}").status_code == 403


def test_universities_keep_their_students(kut, inema):
    c = client_for(kut)
    p = programme(c)
    made = c.post("/api/students", json=student(p)).json()
    other = client_for(inema, email="owner@inema.rw")
    assert other.get("/api/students").json()["total"] == 0
    assert other.get(f"/api/students/{made['id']}").status_code == 404
    assert other.post("/api/students", json=student(p)).status_code == 404  # not their programme
    # Each university numbers its own students from 1.
    q = programme(other)
    assert other.post("/api/students", json=student(q)).json()["reg_number"] == "2026/00001"


def test_demo_university(monkeypatch):
    from app import demo
    from app.db import tenant_session
    from app.models import CurriculumItem, Student
    from sqlalchemy import func, select

    result = demo.seed(date(2026, 11, 29))
    assert result == [(demo.NAME, 56)]
    with tenant_session(demo.org_id()) as db:
        assert db.scalar(select(func.count()).select_from(Student)) == 56
        assert db.scalar(select(func.count()).select_from(CurriculumItem)) == 21
    assert demo.seed(date(2026, 11, 29)) == [(demo.NAME, 0)]
    assert demo.current_year(date(2027, 3, 1))[0] == "2026/2027"
