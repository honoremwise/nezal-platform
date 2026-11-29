from datetime import date, timedelta

from .conftest import client_for, kigali_today
from .test_marks import LECTURER, setup

TODAY = kigali_today()


def test_lecturer_takes_registers_and_attendance_shows_beside_marks(kut):
    c = client_for(kut)
    w = setup(c)
    aline, eric = w["students"]
    lecturer = client_for(kut, role="member", email=LECTURER[0], name=LECTURER[1])
    url = f"/api/attendance/{w['period']}/modules/{w['m1']['id']}"

    register = lecturer.get(url).json()
    assert register["can_take"] and [s["name"] for s in register["students"]] == ["Aline Test", "Eric Test"]
    assert register["students"][0]["rate"] is None  # no class yet

    days = [TODAY - timedelta(days=d) for d in (4, 3, 2, 1)]
    plan = [("present", "absent"), ("late", "absent"), ("present", "excused"), ("absent", "present")]
    for day, (a, e) in zip(days, plan, strict=True):
        r = lecturer.post(f"{url}/sessions", json={"held_on": day.isoformat(), "topic": "Loops",
                                                    "marks": [{"student_id": aline["id"], "status": a},
                                                              {"student_id": eric["id"], "status": e}]})
        assert r.status_code == 201, r.text
    rows = {s["name"]: s for s in r.json()["students"]}
    assert rows["Aline Test"]["rate"] == "75.0" and rows["Aline Test"]["counted"] == 4
    assert rows["Eric Test"]["rate"] == "33.3" and rows["Eric Test"]["counted"] == 3  # excused once: not counted
    assert not rows["Eric Test"]["below"]  # no minimum yet

    # Wrong dates, someone not in the class, someone not teaching it.
    bad = lecturer.post(f"{url}/sessions", json={"held_on": (TODAY + timedelta(days=1)).isoformat(), "marks": []})
    assert bad.json()["detail"]["code"] == "in_future"
    bad = lecturer.post(f"{url}/sessions", json={"held_on": (TODAY - timedelta(days=400)).isoformat(), "marks": []})
    assert bad.json()["detail"]["code"] == "outside_period"
    stranger = c.post("/api/students", json={"first_name": "Zed", "last_name": "Out", "programme_id": w["bit"]["id"],
                                             "admitted_on": "2026-09-01"}).json()
    bad = lecturer.post(f"{url}/sessions", json={"held_on": TODAY.isoformat(), "marks": [{"student_id": stranger["id"], "status": "present"}]})
    assert bad.json()["detail"]["code"] == "not_in_class"
    other = client_for(kut, role="member", email="someone@example.rw", name="Someone")
    assert other.get(url).status_code == 404

    # The registrar sets a minimum: Eric is flagged on the register and on the mark sheet.
    st = c.get("/api/academic/settings").json()
    saved = c.put("/api/academic/settings", json={**st, "min_attendance": 75})
    assert saved.status_code == 200 and saved.json()["min_attendance"] == 75
    rows = {s["name"]: s for s in lecturer.get(url).json()["students"]}
    assert not rows["Aline Test"]["below"] and rows["Eric Test"]["below"]
    sheet = lecturer.get(f"/api/marks/{w['period']}/modules/{w['m1']['id']}").json()
    flags = {s["name"]: s["attendance"]["below"] for s in sheet["students"]}
    assert flags == {"Aline Test": False, "Eric Test": True} and sheet["min_attendance"] == 75

    # Correcting a class: Eric was there after all; deleting one.
    first = lecturer.get(url).json()["sessions"][-1]
    fixed = lecturer.put(f"{url}/sessions/{first['id']}", json={"held_on": first["held_on"],
                         "marks": [{"student_id": aline["id"], "status": "present"}, {"student_id": eric["id"], "status": "present"}]})
    assert {s["name"]: s["rate"] for s in fixed.json()["students"]}["Eric Test"] == "66.7"
    gone = lecturer.delete(f"{url}/sessions/{first['id']}").json()
    assert len(gone["sessions"]) == 3

    # The student sees their own attendance in the portal.
    me = client_for(kut, role="student", email="eric@example.rw", name="Eric Test", app_role="student")
    mine = me.get("/api/student/attendance").json()
    cs101 = next(m for m in mine["modules"] if m["code"] == "CS101")
    assert cs101["rate"] == "50.0" and cs101["below"] and mine["min_attendance"] == 75
