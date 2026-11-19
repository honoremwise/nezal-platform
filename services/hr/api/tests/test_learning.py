"""Training (audiences, sessions, files and links, quizzes and results) and goals with steps and evaluations."""

from datetime import datetime, timedelta, timezone

from app.routes.api import today
from app.routes.learning import parse_questions

from .conftest import client_for
from .test_hr import hire

PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF"
MP4 = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 64


def test_who_takes_a_course_and_by_when(kasha):
    c = client_for(kasha)
    sales = c.post("/api/departments", json={"name": "Sales"}).json()
    eric = hire(c, department_id=sales["id"], email="eric@kasha.rw")
    aline = hire(c, "Aline", "Uwase", email="aline@kasha.rw")
    due = str(today() + timedelta(days=30))

    everyone = c.post("/api/courses", json={"name": "Fire safety", "mandatory": True, "audience": "everyone", "due_date": due})
    assert everyone.status_code == 201, everyone.text
    assert (everyone.json()["people"], everyone.json()["completed"]) == (2, 0)

    chosen = c.post("/api/courses", json={"name": "Selling skills", "audience": "selected", "department_ids": [sales["id"]]}).json()
    assert chosen["people"] == 1
    assert c.post("/api/courses", json={"name": "X", "audience": "selected"}).json()["detail"]["code"] == "required"
    assert c.post("/api/courses", json={"name": "Y", "audience": "new_joiners"}).json()["detail"]["code"] == "required"

    joiners = c.post("/api/courses", json={"name": "Induction", "mandatory": True, "audience": "new_joiners", "due_days": 14}).json()
    assert joiners["people"] == 0  # Eric and Aline joined in 2024
    new = hire(c, "New", "Person", hire_date=str(today() - timedelta(days=3)), email="new@kasha.rw")
    detail = c.get(f"/api/courses/{joiners['id']}").json()
    assert [(e["employee"], e["due_date"]) for e in detail["enrollments"]] == [
        ("New Person", str(today() - timedelta(days=3) + timedelta(days=14)))]

    # HR adds someone by hand; people on a rule are removed by changing the rule.
    added = c.post(f"/api/courses/{chosen['id']}/enrollments", json={"employee_ids": [aline["id"]]}).json()
    assert sorted(e["employee"] for e in added["enrollments"]) == ["Aline Uwase", "Eric Mugisha"]
    by_rule = next(e for e in added["enrollments"] if e["employee"] == "Eric Mugisha")
    assert c.delete(f"/api/enrollments/{by_rule['id']}").json()["detail"]["code"] == "enrollment_by_rule"

    staff = client_for(kasha, role="member", email="new@kasha.rw")
    mine = staff.get("/api/me/training").json()
    assert [r["course"]["name"] for r in mine] == ["Fire safety", "Induction"] or [r["course"]["name"] for r in mine] == ["Induction", "Fire safety"]
    assert all(r["can_mark_done"] for r in mine)  # no quiz, no session: self-study
    done = staff.post(f"/api/me/training/{mine[0]['id']}/done").json()
    assert done["status"] == "completed"
    assert staff.post("/api/courses", json={"name": "Z"}).status_code == 403
    assert new["id"] in [t["employee_id"] for t in c.get(f"/api/employees/{new['id']}/trainings").json()]


def test_sessions_files_quiz_and_results(kasha):
    c = client_for(kasha)
    eric = hire(c, email="eric@kasha.rw")
    hire(c, "Aline", "Uwase", email="aline@kasha.rw")
    course = c.post("/api/courses", json={"name": "Food hygiene", "audience": "everyone", "pass_mark": 60, "max_attempts": 2,
                                          "valid_months": 12}).json()
    start = datetime.now(timezone.utc).replace(microsecond=0) + timedelta(days=7)
    session = c.post(f"/api/courses/{course['id']}/sessions", json={
        "starts_at": start.isoformat(), "ends_at": (start + timedelta(hours=3)).isoformat(), "location": "Kigali, room 2",
        "online_link": "https://meet.example.com/abc", "trainer": "Dr. Mukamana"})
    assert session.status_code == 201, session.text
    assert c.post(f"/api/courses/{course['id']}/sessions", json={
        "starts_at": start.isoformat(), "ends_at": start.isoformat()}).json()["detail"]["code"] == "ends_before_start"
    assert c.post(f"/api/courses/{course['id']}/sessions", json={
        "starts_at": start.isoformat(), "ends_at": (start + timedelta(hours=1)).isoformat(), "online_link": "javascript:alert(1)"}
    ).json()["detail"]["code"] == "bad_link"

    pdf = c.post(f"/api/courses/{course['id']}/materials/file", params={"title": "Handbook", "filename": "hygiene.pdf"}, content=PDF)
    assert pdf.status_code == 201 and pdf.json()["media"] == "pdf"
    video = c.post(f"/api/courses/{course['id']}/materials/file", params={"title": "Hand washing", "filename": "wash.mp4"}, content=MP4)
    assert video.json()["media"] == "video" and video.json()["filename"] == "wash.mp4"
    assert c.post(f"/api/courses/{course['id']}/materials/file", params={"title": "x", "filename": "x.exe"},
                  content=b"MZ\x90\x00").json()["detail"]["code"] == "file_type"
    link = c.post(f"/api/courses/{course['id']}/materials/link", json={"title": "WHO guide", "url": "https://www.who.int/"})
    assert link.status_code == 201

    csv_text = ("Question,Correct,Option A,Option B,Option C\n"
                "How long should you wash your hands?,B,5 seconds,20 seconds,2 minutes\n"
                "Which foods must be kept cold?,A;C,Milk,Bread,Meat\n")
    imported = c.post(f"/api/courses/{course['id']}/questions/import", content=csv_text.encode())
    assert imported.status_code == 200, imported.text
    quiz = imported.json()
    assert [(q["kind"], q["correct"]) for q in quiz] == [("single", [1]), ("multiple", [0, 2])]
    bad = c.post(f"/api/courses/{course['id']}/questions/import", content=b"Q,Z,a,b\n")
    assert bad.json()["detail"] == {"code": "bad_rows", "field": "1"}

    staff = client_for(kasha, role="member", email="eric@kasha.rw")
    row = staff.get("/api/me/training").json()[0]
    assert row["can_take_quiz"] and not row["can_mark_done"] and len(row["materials_list"]) == 3
    assert staff.get(f"/api/materials/{pdf.json()['id']}").headers["content-type"] == "application/pdf"
    outsider = client_for(kasha, role="member", email="nobody@kasha.rw")
    assert outsider.get(f"/api/materials/{pdf.json()['id']}").status_code == 404
    questions = staff.get(f"/api/me/training/{row['id']}/quiz").json()["questions"]
    assert "correct" not in questions[0]

    first = staff.post(f"/api/me/training/{row['id']}/quiz", json={"answers": {quiz[0]["id"]: [0], quiz[1]["id"]: [0]}}).json()
    assert (first["score"], first["passed"], first["wrong"]) == (0, False, [quiz[0]["id"], quiz[1]["id"]])
    second = staff.post(f"/api/me/training/{row['id']}/quiz", json={"answers": {quiz[0]["id"]: [1], quiz[1]["id"]: [2, 0]}}).json()
    assert (second["score"], second["passed"], second["waiting_for_attendance"]) == (100, True, True)  # there is a session
    assert staff.post(f"/api/me/training/{row['id']}/quiz", json={"answers": {}}).json()["detail"]["code"] == "no_attempts_left"

    detail = c.get(f"/api/courses/{course['id']}").json()
    mine = next(e for e in detail["enrollments"] if e["employee_id"] == eric["id"])
    assert (mine["best_score"], mine["attempts"], mine["status"]) == (100, 2, "in_progress")
    assert [(s["answered"], s["right"]) for s in detail["question_stats"]] == [(1, 1), (1, 1)]
    attended = c.put(f"/api/enrollments/{mine['id']}", json={"attended": True}).json()
    assert attended["status"] == "completed"
    record = c.get(f"/api/employees/{eric['id']}/trainings").json()[0]
    assert record["course"] == "Food hygiene" and record["expires_on"] is not None
    assert c.get(f"/api/courses/{course['id']}").json()["average_score"] == 100


def test_csv_with_points_and_semicolons():
    rows, problems = parse_questions("Question;Correct;Points;A;B\nIs Kigali in Rwanda?;A;2;Yes;No\n")
    assert problems == [] and (rows[0].points, rows[0].correct, rows[0].options) == (2, [0], ["Yes", "No"])


def test_goals_with_steps_comments_alignment_and_evaluation(kasha):
    c = client_for(kasha)
    boss = hire(c, "Diane", "Uwera", email="diane@kasha.rw")
    eric = hire(c, manager_id=boss["id"], email="eric@kasha.rw")
    diane = client_for(kasha, role="member", email="diane@kasha.rw")
    me = client_for(kasha, role="member", email="eric@kasha.rw")

    team = diane.post(f"/api/employees/{boss['id']}/goals", json={"title": "Grow sales by 20%"}).json()
    goal = me.post(f"/api/employees/{eric['id']}/goals", json={
        "title": "Open 20 new customer accounts", "parent_id": team["id"], "due_date": str(today() + timedelta(days=90)),
        "milestones": ["List 50 shops", "Visit 30 shops", "Sign 20 accounts"]})
    assert goal.status_code == 201, goal.text
    goal = goal.json()
    assert (goal["milestones_total"], goal["progress"], goal["parent_id"]) == (3, 0, team["id"])
    step = goal["milestones"][0]["id"]
    ticked = me.put(f"/api/milestones/{step}", json={"done": True}).json()
    assert ticked["progress"] == 33 and ticked["milestones"][0]["done_on"] == str(today())
    talked = diane.post(f"/api/goals/{goal['id']}/comments", json={"text": "Start with Nyamirambo."}).json()
    assert talked["comment_list"][0]["author"] and talked["comments"] == 1

    assert me.put(f"/api/goals/{goal['id']}/evaluation", json={"rating": 5}).status_code == 403  # not my own
    for m in goal["milestones"][1:]:
        last = me.put(f"/api/milestones/{m['id']}", json={"done": True}).json()
    assert (last["progress"], last["status"]) == (100, "done")
    rated = diane.put(f"/api/goals/{goal['id']}/evaluation", json={"rating": 4, "evaluation": "Good work, 18 of 20."}).json()
    assert (rated["rating"], rated["relation"]) == (4, "manager")
    assert me.delete(f"/api/goals/{goal['id']}").json()["detail"]["code"] == "goal_evaluated"

    parent = diane.get(f"/api/goals/{team['id']}").json()
    assert [g["title"] for g in parent["aligned"]] == ["Open 20 new customer accounts"]
    assert diane.put(f"/api/goals/{team['id']}", json={"title": "Grow sales by 20%", "parent_id": goal["id"]}
                     ).json()["detail"]["code"] == "invalid"  # no circles
    assert {g["title"] for g in diane.get("/api/goals").json()} == {"Grow sales by 20%", "Open 20 new customer accounts"}
    assert [g["title"] for g in me.get("/api/goals").json()] == ["Open 20 new customer accounts"]
    assert len(c.get("/api/goals", params={"status": "done"}).json()) == 1
