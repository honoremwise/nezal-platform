"""Staff surveys with their own questions, anonymous answers, and results."""

from datetime import timedelta

from app.routes.api import today

from .conftest import client_for
from .test_hr import hire


def answer(kasha, email, survey_id, answers):
    return client_for(kasha, role="member", email=email).post(f"/api/surveys/{survey_id}/answer", json={"answers": answers})


def test_build_open_answer_and_read_the_results(kasha, simba):
    c = client_for(kasha)
    sales = c.post("/api/departments", json={"name": "Sales"}).json()["id"]
    store = c.post("/api/departments", json={"name": "Store"}).json()["id"]
    people = [("a@k.rw", sales), ("b@k.rw", sales), ("c@k.rw", sales), ("d@k.rw", store)]
    for i, (email, dept) in enumerate(people):
        hire(c, f"P{i}", "Person", email=email, department_id=dept)

    templates = {t["key"]: t for t in c.get("/api/surveys/templates").json()}
    assert len(templates["satisfaction"]["questions"]) >= 10
    staff = client_for(kasha, role="member", email="a@k.rw")
    assert staff.get("/api/surveys/templates").status_code == 403

    bad = c.post("/api/surveys", json={"title": "x", "questions": [{"type": "choice", "text": "Pick", "options": ["One"]}]})
    assert bad.status_code == 422
    survey = c.post("/api/surveys", json={
        "title": "Q4 satisfaction", "by_department": True, "closes_on": str(today() + timedelta(days=7)),
        "questions": [
            {"type": "scale", "text": "I am satisfied with my job."},
            {"type": "nps", "text": "Would you recommend working here?"},
            {"type": "yes_no", "text": "Do you have what you need?"},
            {"type": "multi", "text": "What would help?", "options": ["Training", "Pay", "Tools"], "required": False},
            {"type": "choice", "text": "Workload", "options": ["Low", "Right", "High"]},
            {"type": "text", "text": "Anything else?", "required": False},
        ]}).json()
    assert survey["status"] == "draft" and [q["id"] for q in survey["questions"]] == ["q1", "q2", "q3", "q4", "q5", "q6"]
    assert staff.get(f"/api/surveys/{survey['id']}").status_code == 404  # drafts are not shown to staff
    edited = c.put(f"/api/surveys/{survey['id']}", json={**survey, "questions": survey["questions"][:5] + [
        {"type": "text", "text": "Anything else to tell us?", "required": False}]}).json()
    assert edited["questions"][5]["text"] == "Anything else to tell us?" and edited["questions"][0]["id"] == "q1"
    sid = survey["id"]
    assert answer(kasha, "a@k.rw", sid, {"q1": 4}).json()["detail"]["code"] == "not_found"  # a draft is invisible to staff
    assert c.post(f"/api/surveys/{sid}/open").json()["status"] == "open"
    assert c.delete(f"/api/surveys/{sid}").json()["detail"]["code"] == "survey_not_draft"

    good = {"q1": 4, "q2": 9, "q3": True, "q4": ["Training", "Pay"], "q5": "Right", "q6": "More training please"}
    assert answer(kasha, "a@k.rw", sid, {**good, "q1": 7}).json()["detail"] == {"code": "bad_answer", "field": "q1"}
    assert answer(kasha, "a@k.rw", sid, {**good, "q5": "Huge"}).json()["detail"]["code"] == "bad_answer"
    assert answer(kasha, "a@k.rw", sid, {"q1": 4}).json()["detail"] == {"code": "answer_required", "field": "q2"}
    assert c.get(f"/api/surveys/{sid}/results").json()["too_few"] is True

    me = client_for(kasha, role="member", email="a@k.rw")
    assert me.post(f"/api/surveys/{sid}/answer", json={"answers": good}).status_code == 201
    assert me.post(f"/api/surveys/{sid}/answer", json={"answers": good}).json()["detail"]["code"] == "already_answered"
    assert next(s for s in me.get("/api/surveys").json() if s["id"] == sid)["answered"] is True
    answer(kasha, "b@k.rw", sid, {"q1": 5, "q2": 10, "q3": True, "q5": "High"})
    answer(kasha, "c@k.rw", sid, {"q1": 2, "q2": 3, "q3": False, "q4": ["Pay"], "q5": "High", "q6": "  "})
    answer(kasha, "d@k.rw", sid, {"q1": 3, "q2": 6, "q3": True, "q5": "Low"})

    r = c.get(f"/api/surveys/{sid}/results").json()
    assert (r["responses"], r["staff"], r["response_rate"], r["too_few"]) == (4, 4, 100, False)
    q = {x["id"]: x for x in r["results"]}
    assert q["q1"]["average"] == 3.5 and q["q1"]["distribution"] == [0, 1, 1, 1, 1] and q["q1"]["favourable"] == 50
    assert q["q2"]["score"] == 0 and (q["q2"]["promoters"], q["q2"]["detractors"]) == (50, 50)
    assert (q["q3"]["yes"], q["q3"]["yes_percent"]) == (3, 75)
    assert {o["option"]: o["count"] for o in q["q4"]["options"]} == {"Training": 1, "Pay": 2, "Tools": 0}
    assert q["q4"]["answered"] == 2
    assert {o["option"]: o["count"] for o in q["q5"]["options"]} == {"Low": 1, "Right": 1, "High": 2}
    assert q["q6"]["texts"] == ["More training please"]
    assert r["index"] == round(100 * (3.5 - 1) / 4) and r["enps"] == 0
    assert r["departments"] == [{"department": "Sales", "responses": 3, "index": round(100 * (11 / 3 - 1) / 4),
                                 "enps": 33, "averages": {"q1": 3.67, "q2": 7.33}}]
    assert r["departments_hidden"] == 1  # Store has one answer: not shown on its own
    assert "voter" not in str(r) and "a@k.rw" not in str(r)
    assert client_for(simba).get(f"/api/surveys/{sid}/results").status_code == 404
    assert staff.get(f"/api/surveys/{sid}/results").status_code == 403

    # A second round with the same question: results show the change.
    c.post(f"/api/surveys/{sid}/close")
    again = c.post("/api/surveys", json={"title": "Q1 satisfaction", "questions": [
        {"type": "scale", "text": "I am satisfied with my job."}]}).json()
    c.post(f"/api/surveys/{again['id']}/open")
    for email, score in (("a@k.rw", 5), ("b@k.rw", 5), ("c@k.rw", 4)):
        answer(kasha, email, again["id"], {"q1": score})
    later = c.get(f"/api/surveys/{again['id']}/results").json()
    assert later["results"][0]["previous"] == 3.5 and later["previous"]["title"] == "Q4 satisfaction"
    assert [h["title"] for h in later["history"]][-2:] == ["Q4 satisfaction", "Q1 satisfaction"]


def test_closing_day_and_staff_see_only_open_surveys(kasha):
    c = client_for(kasha)
    hire(c, email="eric@kasha.rw")
    draft = c.post("/api/surveys", json={"title": "Pulse", "questions": [{"type": "scale", "text": "How was the month?"}]}).json()
    staff = client_for(kasha, role="member", email="eric@kasha.rw")
    assert staff.get("/api/surveys").json() == []
    c.post(f"/api/surveys/{draft['id']}/open")
    assert [s["title"] for s in staff.get("/api/surveys").json()] == ["Pulse"]
    assert c.put(f"/api/surveys/{draft['id']}", json={**draft, "closes_on": str(today() - timedelta(days=1))}
                 ).json()["detail"]["code"] == "date_in_past"
    assert c.delete(f"/api/surveys/{draft['id']}").status_code == 409
    other = c.post("/api/surveys", json={"title": "Draft", "questions": [{"type": "text", "text": "Ideas?"}]}).json()
    assert c.delete(f"/api/surveys/{other['id']}").status_code == 204
