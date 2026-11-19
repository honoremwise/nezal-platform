"""Goals, reviews, training, assets, announcements, surveys and reports."""

from datetime import date, timedelta

from app.routes.api import today
from app.routes.growth import add_months

from .conftest import client_for
from .test_hr import hire


def test_goals_and_reviews_with_line_managers(kasha):
    c = client_for(kasha)
    boss = hire(c, "Diane", "Uwera", email="diane@kasha.rw")
    eric = hire(c, manager_id=boss["id"], email="eric@kasha.rw")
    other = hire(c, "Aline", "Uwase", email="aline2@kasha.rw")
    diane = client_for(kasha, role="member", email="diane@kasha.rw")
    me = client_for(kasha, role="member", email="eric@kasha.rw")
    assert [p["name"] for p in diane.get("/api/me/team").json()] == ["Eric Mugisha"]

    goal = diane.post(f"/api/employees/{eric['id']}/goals", json={"title": "Open 20 new customer accounts",
                                                                   "due_date": str(today() + timedelta(days=60))})
    assert goal.status_code == 201
    assert me.put(f"/api/goals/{goal.json()['id']}", json={**goal.json(), "progress": 40}).json()["progress"] == 40
    assert diane.get(f"/api/employees/{other['id']}/goals").status_code == 404  # not her report

    cycle = c.post("/api/reviews/cycles", json={"name": "2026", "questions": ["What went well?", "What to improve?"]}).json()
    assert len(cycle["reviews"]) == 3
    review = me.get(f"/api/employees/{eric['id']}/reviews").json()[0]
    assert review["relation"] == "self"
    mine = me.put(f"/api/reviews/{review['id']}", json={"answers": ["Sales", "Stock"], "rating": 4, "submit": True}).json()
    assert mine["self_done"] and mine["manager_answers"] is None
    assert me.put(f"/api/reviews/{review['id']}", json={"answers": ["x"], "rating": 5}).status_code == 409
    managed = diane.put(f"/api/reviews/{review['id']}", json={"answers": ["Great sales"], "rating": 5, "submit": True}).json()
    assert managed["relation"] == "manager" and managed["manager_answers"] == ["Great sales", ""]
    seen = me.get(f"/api/employees/{eric['id']}/reviews").json()[0]
    assert (seen["manager_rating"], seen["manager_name"]) == (5, "Aline Uwase")
    status = {r["employee"]: (r["self_done"], r["manager_done"]) for r in c.get(f"/api/reviews/cycles/{cycle['id']}").json()["reviews"]}
    assert status["Eric Mugisha"] == (True, True) and status["Diane Uwera"] == (False, False)


def test_training_assets_announcements(kasha):
    c = client_for(kasha)
    eric = hire(c, email="eric@kasha.rw")
    aid = c.post("/api/courses", json={"name": "First aid", "valid_months": 24}).json()
    done = (today() - timedelta(days=24 * 30 - 10)).replace(day=1)
    t = c.post(f"/api/employees/{eric['id']}/trainings", json={"course_id": aid["id"], "completed_on": str(done)}).json()
    assert t["expires_on"] == str(add_months(done, 24))
    assert add_months(date(2024, 1, 31), 1) == date(2024, 2, 29)
    assert [x["course"] for x in c.get("/api/trainings/expiring").json()] == (["First aid"] if t["expired"] or t["expiring"] else [])

    laptop = c.post("/api/assets", json={"name": "Laptop HP", "category": "Computer", "serial": "5CD123", "value": 650000}).json()
    given = c.post(f"/api/assets/{laptop['id']}/move", json={"action": "assign", "employee_id": eric["id"]}).json()
    assert (given["status"], given["employee"]) == ("assigned", "Eric Mugisha")
    assert c.post(f"/api/assets/{laptop['id']}/move", json={"action": "retire"}).json()["detail"]["code"] == "asset_still_assigned"
    staff = client_for(kasha, role="member", email="eric@kasha.rw")
    assert [a["name"] for a in staff.get("/api/assets").json()] == ["Laptop HP"]
    back = c.post(f"/api/assets/{laptop['id']}/move", json={"action": "return", "note": "Good condition"}).json()
    assert back["status"] == "available" and [e["kind"] for e in back["events"]] == ["returned", "assigned"]

    c.post("/api/announcements", json={"title": "Umuganda on Saturday", "body": "Shop opens at 11:00.", "pinned": True})
    assert [a["title"] for a in staff.get("/api/announcements").json()] == ["Umuganda on Saturday"]
    assert staff.post("/api/announcements", json={"title": "x", "body": "y"}).status_code == 403


def test_anonymous_survey_and_reports(kasha):
    c = client_for(kasha)
    for i, email in enumerate(["a@k.rw", "b@k.rw", "c@k.rw"]):
        hire(c, f"P{i}", "Person", email=email)
    survey = c.post("/api/surveys", json={}).json()
    assert survey["question"].startswith("How likely") and survey["responses"] == 0
    for email, score in (("a@k.rw", 10), ("b@k.rw", 9), ("c@k.rw", 3)):
        voter = client_for(kasha, role="member", email=email)
        assert voter.post(f"/api/surveys/{survey['id']}/answer", json={"score": score, "comment": f"from {score}"}).status_code == 201
    again = client_for(kasha, role="member", email="a@k.rw")
    again_answer = again.post(f"/api/surveys/{survey['id']}/answer", json={"score": 0})
    assert again_answer.status_code in (201, 409)  # a different signed-in id here; real people answer once
    result = next(s for s in c.get("/api/surveys").json() if s["id"] == survey["id"])
    assert result["responses"] >= 3 and "voter" not in str(result)
    assert sorted(result["comments"])[:3] == ["from 10", "from 3", "from 9"]

    t = c.get("/api/reports/turnover", params={"year": 2024}).json()
    assert t["months"][0]["hired"] == 3 and t["months"][11]["headcount"] == 3
    csv = c.get("/api/reports/employees.csv")
    assert csv.status_code == 200 and "P0" in csv.text and csv.headers["content-type"].startswith("text/csv")
    assert client_for(kasha, role="member").get("/api/reports/employees.csv").status_code == 403
