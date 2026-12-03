"""Nezal Projects: teams and projects, who sees and changes what, tasks in sections (list and board), subtasks,
dependencies, completing, My Tasks, comments with mentions, likes and followers, the Inbox, status updates,
portfolios, goals, deadline reminders, and one business never seeing another's work."""

from datetime import date, timedelta

from .conftest import client_for

STAFF = "olivier@kasha.rw"
OTHER = "grace@kasha.rw"


def staff(kasha, email=STAFF, name="Olivier Niyonzima"):
    return client_for(kasha, role="member", email=email, name=name)


def new_project(c, name="Launch Musanze", **extra):
    team = c.get("/api/teams").json()[0]["id"]
    return c.post("/api/projects", json={"name": name, "team_id": team, **extra}).json()


def test_a_new_business_has_a_team_and_anyone_makes_projects(kasha):
    owner = client_for(kasha)
    me = owner.get("/api/me").json()
    assert me["is_admin"] and any(a["code"] == "projects" for a in me["applications"])
    teams = owner.get("/api/teams").json()
    assert [t["name"] for t in teams] == ["Company"]
    olivier = staff(kasha)
    p = new_project(olivier, sections=["Plan", "Build", "Ship"])
    assert p["my_role"] == "owner" and [s["name"] for s in p["sections"]] == ["Plan", "Build", "Ship"]
    assert [m["email"] for m in p["members"]] == [STAFF]
    assert owner.get(f"/api/projects/{p['id']}").json()["my_role"] == "admin"
    assert [t["projects"][0]["name"] for t in owner.get("/api/teams").json()] == ["Launch Musanze"]


def test_private_projects_and_commenters(kasha):
    owner = client_for(kasha)
    secret = new_project(owner, "Board pack", is_private=True)
    owner.put(f"/api/projects/{secret['id']}/members", json={"members": [
        {"email": "aline@example.rw", "role": "owner"}, {"email": STAFF, "name": "Olivier Niyonzima", "role": "commenter"}]})
    olivier, grace = staff(kasha), staff(kasha, OTHER, "Grace Ishimwe")
    assert grace.get(f"/api/projects/{secret['id']}").status_code == 404
    assert all(p["name"] != "Board pack" for p in grace.get("/api/projects").json())
    assert olivier.get(f"/api/projects/{secret['id']}").json()["my_role"] == "commenter"
    refused = olivier.post("/api/tasks", json={"name": "x", "project_id": secret["id"]})
    assert refused.json()["detail"]["code"] == "commenters_only_comment"
    task = owner.post("/api/tasks", json={"name": "Read the pack", "project_id": secret["id"]}).json()
    assert olivier.post(f"/api/tasks/{task['id']}/comments", json={"text": "<p>Done reading</p>"}).status_code == 201
    no_owner = owner.put(f"/api/projects/{secret['id']}/members", json={"members": [{"email": STAFF, "role": "editor"}]})
    assert no_owner.json()["detail"]["code"] == "project_needs_owner"


def test_tasks_in_sections_move_complete_and_have_subtasks(kasha, outbox):
    owner = client_for(kasha)
    olivier = staff(kasha)
    p = new_project(owner)
    todo, doing, done = (s["id"] for s in p["sections"])
    a = owner.post("/api/tasks", json={"name": "Rent the shop", "project_id": p["id"], "assignee_email": STAFF,
                                        "due_date": (date.today() + timedelta(days=5)).isoformat()}).json()
    b = owner.post("/api/tasks", json={"name": "Hire staff", "project_id": p["id"]}).json()
    c = owner.post("/api/tasks", json={"name": "Paint", "project_id": p["id"], "index": 0}).json()
    assert a["section_id"] == todo and [m["To"] for m in outbox] == [STAFF]
    assert sorted(a["followers"]) == sorted(["aline@example.rw", STAFF])
    order = [t["name"] for t in sorted(owner.get(f"/api/projects/{p['id']}").json()["tasks"], key=lambda t: t["position"])]
    assert order == ["Paint", "Rent the shop", "Hire staff"]

    moved = owner.post(f"/api/tasks/{b['id']}/move", json={"section_id": doing, "index": 0}).json()
    assert moved["section_id"] == doing
    assert moved["stories"][-1]["text"] == "moved this task to Doing"

    sub = owner.post("/api/tasks", json={"name": "Sign the lease", "parent_id": a["id"]}).json()
    assert sub["parent_id"] == a["id"] and sub["project_id"] == p["id"] and sub["parents"][0]["name"] == "Rent the shop"
    owner.post(f"/api/tasks/{sub['id']}/complete", json={"completed": True})
    detail = owner.get(f"/api/tasks/{a['id']}").json()
    assert detail["subtask_count"] == 1 and detail["subtasks_done"] == 1 and len(detail["subtasks"]) == 1

    outbox.clear()
    done_a = olivier.post(f"/api/tasks/{a['id']}/complete", json={"completed": True}).json()
    assert done_a["completed"] and done_a["completed_at"]
    assert [m["To"] for m in outbox] == ["aline@example.rw"]  # the follower hears, not who completed it
    owner.post(f"/api/tasks/{c['id']}/move", json={"section_id": done})
    listed = owner.get("/api/projects").json()[0]
    assert listed["task_count"] == 3 and listed["tasks_done"] == 1 and listed["progress"] == 33


def test_dependencies_refuse_circles(kasha):
    owner = client_for(kasha)
    p = new_project(owner)
    a, b, c = (owner.post("/api/tasks", json={"name": n, "project_id": p["id"]}).json() for n in ("Design", "Build", "Test"))
    owner.post(f"/api/tasks/{b['id']}/dependencies", json={"blocked_by_id": a["id"]})
    got = owner.post(f"/api/tasks/{c['id']}/dependencies", json={"blocked_by_id": b["id"]}).json()
    assert got["blocked_by"][0]["name"] == "Build" and got["blocked"]
    circle = owner.post(f"/api/tasks/{a['id']}/dependencies", json={"blocked_by_id": c["id"]})
    assert circle.json()["detail"]["code"] == "dependency_circle"
    assert len(owner.get(f"/api/projects/{p['id']}").json()["dependencies"]) == 2
    owner.delete(f"/api/tasks/{c['id']}/dependencies/{b['id']}")
    assert owner.get(f"/api/tasks/{c['id']}").json()["blocked_by"] == []


def test_my_tasks_buckets_and_private_tasks(kasha):
    owner = client_for(kasha)
    olivier = staff(kasha)
    p = new_project(owner)
    today = date.today()
    late = owner.post("/api/tasks", json={"name": "Pay rent", "project_id": p["id"], "assignee_email": STAFF,
                                           "due_date": (today - timedelta(days=1)).isoformat()}).json()
    later = owner.post("/api/tasks", json={"name": "Plan Q2", "project_id": p["id"], "assignee_email": STAFF}).json()
    mine = olivier.post("/api/tasks", json={"name": "Call the bank", "my_bucket": "today"}).json()
    assert mine["assignee_email"] == STAFF and mine["project_id"] is None
    buckets = {t["name"]: t["my_bucket"] for t in olivier.get("/api/my-tasks").json()}
    assert buckets == {"Pay rent": "today", "Plan Q2": "recent", "Call the bank": "today"}
    olivier.post(f"/api/tasks/{later['id']}/my-move", json={"bucket": "later"})
    assert {t["name"]: t["my_bucket"] for t in olivier.get("/api/my-tasks").json()}["Plan Q2"] == "later"
    assert owner.post(f"/api/tasks/{later['id']}/my-move", json={"bucket": "today"}).json()["detail"]["code"] == "only_your_tasks"
    assert owner.get(f"/api/tasks/{mine['id']}").status_code == 200  # administrators see everything
    assert staff(kasha, OTHER, "Grace").get(f"/api/tasks/{mine['id']}").status_code == 404
    home = olivier.get("/api/home").json()
    assert [t["name"] for t in home["overdue"]] == ["Pay rent"] and home["stats"]["overdue"] == 1
    olivier.post(f"/api/tasks/{late['id']}/complete", json={"completed": True})
    assert [t["name"] for t in olivier.get("/api/my-tasks", params={"completed": True}).json()] == ["Pay rent"]


def test_comments_mentions_likes_and_the_inbox(kasha, outbox):
    owner = client_for(kasha)
    olivier = staff(kasha)
    grace = staff(kasha, OTHER, "Grace Ishimwe")
    p = new_project(owner)
    t = owner.post("/api/tasks", json={"name": "Price list", "project_id": p["id"], "assignee_email": STAFF}).json()
    outbox.clear()
    after = olivier.post(f"/api/tasks/{t['id']}/comments", json={"text": "<p>@Grace Ishimwe can you check the prices?</p>"}).json()
    comment = [s for s in after["stories"] if s["kind"] == "comment"][0]
    assert comment["by"] == "Olivier Niyonzima"
    assert sorted((m["To"], m["Subject"]) for m in outbox) == [
        ("aline@example.rw", "Olivier Niyonzima commented on Price list"), (OTHER, "Olivier Niyonzima mentioned you on Price list")]
    assert OTHER in after["followers"]
    inbox = grace.get("/api/inbox").json()
    assert inbox["unread"] == 1 and inbox["items"][0]["kind"] == "mentioned"
    assert inbox["items"][0]["link"] == f"/tasks/{t['id']}" and inbox["items"][0]["project"]["name"] == "Launch Musanze"
    grace.post(f"/api/inbox/{inbox['items'][0]['id']}/archive")
    assert grace.get("/api/inbox").json()["items"] == []
    assert len(grace.get("/api/inbox", params={"archived": True}).json()["items"]) == 1
    liked = owner.post(f"/api/stories/{comment['id']}/like").json()
    assert [s for s in liked["stories"] if s["kind"] == "comment"][0]["likes"] == 1
    assert owner.post(f"/api/tasks/{t['id']}/like").json()["likes"] == 1
    unfollowed = owner.post(f"/api/tasks/{t['id']}/follow", json={"follow": False}).json()
    assert "aline@example.rw" not in unfollowed["followers"]


def test_status_updates_and_portfolios(kasha, outbox):
    owner = client_for(kasha)
    p = new_project(owner, due_date=(date.today() + timedelta(days=30)).isoformat())
    owner.put(f"/api/projects/{p['id']}/members", json={"members": [
        {"email": "aline@example.rw", "role": "owner"}, {"email": STAFF, "role": "editor"}]})
    outbox.clear()
    after = owner.post(f"/api/projects/{p['id']}/status", json={"status": "at_risk", "title": "Waiting for the landlord",
                                                                 "body": "<p>The lease is late.</p>"}).json()
    assert after["status"] == "at_risk" and after["updates"][0]["title"] == "Waiting for the landlord"
    assert [m["To"] for m in outbox] == [STAFF]
    q = new_project(owner, "Loyalty card")
    pf = owner.post("/api/portfolios", json={"name": "2027 launches"}).json()
    for project in (p, q):
        pf = owner.post(f"/api/portfolios/{pf['id']}/projects", json={"project_id": project["id"]}).json()
    assert [x["name"] for x in pf["projects"]] == ["Launch Musanze", "Loyalty card"]
    assert pf["status_counts"]["at_risk"] == 1 and pf["status_counts"]["no_update"] == 1
    assert owner.get("/api/portfolios").json()[0]["count"] == 2
    assert staff(kasha).put(f"/api/portfolios/{pf['id']}", json={"name": "x"}).json()["detail"]["code"] == "portfolio_owner_only"


def test_goals_by_number_and_by_projects(kasha):
    owner = client_for(kasha)
    p = new_project(owner)
    for i in range(4):
        t = owner.post("/api/tasks", json={"name": f"Step {i}", "project_id": p["id"]}).json()
        if i == 0:
            owner.post(f"/api/tasks/{t['id']}/complete", json={"completed": True})
    company = owner.post("/api/goals", json={"title": "Grow in the North", "period": "FY2027", "metric": "currency", "unit": "RWF",
                                             "start_value": 0, "target_value": 60_000_000}).json()
    assert company["progress"] == 0 and company["status"] == "on_track"
    updated = owner.post(f"/api/goals/{company['id']}/updates", json={"value": 15_000_000, "note": "First month"}).json()
    assert updated["progress"] == 25 and updated["updates"][0]["note"] == "First month"
    team = owner.get("/api/teams").json()[0]["id"]
    sub = owner.post("/api/goals", json={"title": "Open Musanze", "period": "FY2027", "metric": "projects", "team_id": team,
                                         "parent_id": company["id"], "project_ids": [p["id"]], "status": "at_risk"}).json()
    assert sub["progress"] == 25 and sub["status"] == "at_risk" and sub["projects"][0]["name"] == "Launch Musanze"
    assert owner.get(f"/api/goals/{company['id']}").json()["children"][0]["title"] == "Open Musanze"
    assert owner.post(f"/api/goals/{sub['id']}/updates", json={"value": 3}).json()["detail"]["code"] == "goal_has_no_number"
    assert staff(kasha).post(f"/api/goals/{company['id']}/updates", json={"value": 1}).json()["detail"]["code"] == "goal_owner_only"


def test_reminders_before_the_deadline_and_when_late(kasha, outbox):
    from app import worker

    owner = client_for(kasha)
    p = new_project(owner)
    today = worker.today_here()
    owner.post("/api/tasks", json={"name": "Pay the rent", "project_id": p["id"], "assignee_email": STAFF,
                                    "due_date": (today + timedelta(days=1)).isoformat()})
    owner.post("/api/tasks", json={"name": "Order paper", "project_id": p["id"], "assignee_email": OTHER,
                                    "due_date": (today - timedelta(days=2)).isoformat()})
    owner.post("/api/tasks", json={"name": "Later", "project_id": p["id"], "assignee_email": STAFF,
                                    "due_date": (today + timedelta(days=9)).isoformat()})
    outbox.clear()
    assert worker.run_for(str(kasha.id), today) == 2
    assert sorted((m["To"], m["Subject"]) for m in outbox) == [(OTHER, "Late: Order paper"), (STAFF, "Due tomorrow: Pay the rent")]
    assert worker.run_for(str(kasha.id), today) == 0


def test_one_business_never_sees_another(kasha, simba):
    k = client_for(kasha)
    s = client_for(simba, email="john@simba.rw")
    p = new_project(k, "Kasha secret")
    t = k.post("/api/tasks", json={"name": "Kasha task", "project_id": p["id"]}).json()
    assert s.get(f"/api/projects/{p['id']}").status_code == 404
    assert s.get(f"/api/tasks/{t['id']}").status_code == 404
    assert s.get("/api/search", params={"q": "Kasha"}).json() == {"projects": [], "tasks": []}
    assert k.get("/api/search", params={"q": "Kasha"}).json()["tasks"][0]["name"] == "Kasha task"
