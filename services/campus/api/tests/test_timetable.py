from .conftest import client_for
from .test_marks import LECTURER, setup


def test_rooms_classes_and_clashes(kut, inema):
    c = client_for(kut)
    w = setup(c)
    period, m1, m2 = w["period"], w["m1"], w["m2"]
    small = c.post("/api/timetable/rooms", json={"code": "b101", "name": "Block B, room 101", "capacity": 1}).json()
    hall = c.post("/api/timetable/rooms", json={"code": "HALL", "name": "Main hall", "capacity": 300}).json()
    assert small["code"] == "B101"
    assert c.post("/api/timetable/rooms", json={"code": "B101", "name": "Again", "capacity": 5}).status_code == 409

    url = f"/api/timetable/{period}/classes"
    first = c.post(url, json={"module_id": m1["id"], "weekday": 1, "starts_at": "08:00", "ends_at": "10:00", "room_id": small["id"]})
    assert first.status_code == 201, first.text
    cls = first.json()
    assert cls["lecturer_email"] == LECTURER[0]  # the module's lecturer, by default
    assert cls["students"] == 2 and cls["room_small"]  # two students, one seat: accepted with a warning

    def clash(body):
        r = c.post(url, json={"weekday": 1, "starts_at": "09:00", "ends_at": "11:00", **body})
        return r.status_code, r.json()["detail"]
    # Same room, overlapping time.
    assert clash({"module_id": m2["id"], "room_id": small["id"], "lecturer_email": "other@example.rw"}) == (
        409, {"code": "room_busy", "with": "CS101 08:00–10:00"})
    # Same lecturer.
    assert clash({"module_id": m2["id"], "room_id": hall["id"], "lecturer_email": LECTURER[0]})[1]["code"] == "lecturer_busy"
    # Same students: MA101 is also core for BIT year 1 in this period.
    assert clash({"module_id": m2["id"], "room_id": hall["id"], "lecturer_email": "other@example.rw"})[1]["code"] == "students_busy"
    # Back to back is fine.
    ok = c.post(url, json={"module_id": m2["id"], "weekday": 1, "starts_at": "10:00", "ends_at": "12:00", "room_id": small["id"],
                           "lecturer_email": "other@example.rw", "lecturer_name": "Other Lecturer", "kind": "tutorial"})
    assert ok.status_code == 201, ok.text
    assert c.post(url, json={"module_id": m2["id"], "weekday": 2, "starts_at": "12:00", "ends_at": "11:00"}).json()["detail"]["code"] == "ends_before_start"

    # Moving the tutorial onto the lecture's time is refused; to Tuesday it is fine.
    moved = c.put(f"/api/timetable/classes/{ok.json()['id']}", json={"module_id": m2["id"], "weekday": 1, "starts_at": "09:30",
                                                                     "ends_at": "10:30", "lecturer_email": "other@example.rw"})
    assert moved.json()["detail"]["code"] == "students_busy"
    moved = c.put(f"/api/timetable/classes/{ok.json()['id']}", json={"module_id": m2["id"], "weekday": 2, "starts_at": "09:30",
                                                                     "ends_at": "10:30", "lecturer_email": "other@example.rw"})
    assert moved.status_code == 200 and moved.json()["weekday"] == 2

    week = c.get(f"/api/timetable/{period}", params={"programme_id": w["bit"]["id"], "study_year": 1}).json()
    assert [(x["module"]["code"], x["weekday"]) for x in week["classes"]] == [("CS101", 1), ("MA101", 2)]
    assert [x["module"]["code"] for x in c.get(f"/api/timetable/{period}", params={"room_id": hall["id"]}).json()["classes"]] == []

    # The lecturer sees their own week; only the registrar's office changes it.
    lecturer = client_for(kut, role="member", email=LECTURER[0], name=LECTURER[1])
    mine = lecturer.get("/api/timetable/mine/week").json()
    assert [x["module"]["code"] for x in mine[0]["classes"]] == ["CS101"]
    assert lecturer.post(url, json={"module_id": m1["id"], "weekday": 3, "starts_at": "08:00", "ends_at": "09:00"}).status_code == 403

    # A student sees the classes of the modules they are registered for.
    aline = client_for(kut, role="student", email="aline@example.rw", name="Aline Test", app_role="student")
    theirs = aline.get("/api/student/timetable").json()
    assert sorted(x["module"]["code"] for x in theirs[0]["classes"]) == ["CS101", "MA101"]

    # Another university sees none of it.
    assert client_for(inema).get("/api/timetable/rooms").json() == []
    assert client_for(inema).get(f"/api/timetable/{period}").status_code == 404

    assert c.delete(f"/api/timetable/classes/{cls['id']}").status_code == 204
    assert len(c.get(f"/api/timetable/{period}").json()["classes"]) == 1


def test_demo_timetable_and_offices():
    from datetime import date

    from sqlalchemy import func, select

    from app import demo
    from app.db import tenant_session
    from app.models import ClassSlot, Room, StaffRole

    demo.seed(date(2026, 11, 29))
    demo.seed(date(2026, 11, 29))  # twice: nothing added the second time
    with tenant_session(demo.org_id()) as db:
        assert db.scalar(select(func.count()).select_from(Room)) == len(demo.ROOMS)
        slots = db.scalars(select(ClassSlot)).all()
        assert slots and len({s.module_id for s in slots}) == len(slots)  # each module placed once
        assert {r.office for r in db.scalars(select(StaffRole))} == {"admissions", "finance"}
