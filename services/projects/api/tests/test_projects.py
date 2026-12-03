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


def test_changes_made_offline_are_recorded_once_and_clashes_are_returned(kasha):
    """A phone without internet sends its changes later: each with its own id (sent twice, recorded once), and edits
    with the values the person saw, so the server can say when someone else changed the same thing meanwhile."""
    import uuid

    owner = client_for(kasha)
    olivier = staff(kasha)
    p = new_project(owner)
    made = str(uuid.uuid4())
    first = owner.post("/api/tasks", json={"id": made, "name": "Order paint", "project_id": p["id"]})
    again = owner.post("/api/tasks", json={"id": made, "name": "Order paint", "project_id": p["id"]})
    assert first.status_code == again.status_code == 201 and first.json()["id"] == again.json()["id"] == made
    assert [t["name"] for t in owner.get(f"/api/projects/{p['id']}").json()["tasks"]].count("Order paint") == 1

    said = str(uuid.uuid4())
    for _ in range(2):
        owner.post(f"/api/tasks/{made}/comments", json={"id": said, "text": "<p>Blue please</p>"})
    stories = owner.get(f"/api/tasks/{made}").json()["stories"]
    assert sum(1 for s in stories if s["kind"] == "comment") == 1

    # Offline, the owner moves the due date from none to the 10th; meanwhile Olivier set it to the 12th.
    owner.put(f"/api/projects/{p['id']}/members", json={"members": [
        {"email": "aline@example.rw", "role": "owner"}, {"email": STAFF, "name": "Olivier Niyonzima", "role": "editor"}]})
    olivier.patch(f"/api/tasks/{made}", json={"due_date": "2027-01-12"})
    clash = owner.patch(f"/api/tasks/{made}", json={"due_date": "2027-01-10", "was": {"due_date": None}})
    assert clash.status_code == 409
    d = clash.json()["detail"]
    assert d["code"] == "changed_meanwhile" and d["fields"] == ["due_date"] and d["current"]["due_date"] == "2027-01-12"
    # Another field is no clash; nor the same value both ways.
    assert owner.patch(f"/api/tasks/{made}", json={"priority": "high", "was": {"priority": None}}).status_code == 200
    assert owner.patch(f"/api/tasks/{made}", json={"due_date": "2027-01-12", "was": {"due_date": None}}).status_code == 200
    # The owner chose their version: sent again over what is there now.
    kept = owner.patch(f"/api/tasks/{made}", json={"due_date": "2027-01-10", "was": {"due_date": "2027-01-12"}})
    assert kept.status_code == 200 and kept.json()["due_date"] == "2027-01-10"
    # Completing offline when someone else already reopened it.
    olivier.post(f"/api/tasks/{made}/complete", json={"completed": True})
    olivier.post(f"/api/tasks/{made}/complete", json={"completed": False})
    assert owner.post(f"/api/tasks/{made}/complete", json={"completed": True, "was": {"completed": False}}).status_code == 200
    late = olivier.post(f"/api/tasks/{made}/complete", json={"completed": False, "was": {"completed": False}})
    assert late.status_code == 409 and late.json()["detail"]["current"]["completed"] is True


def test_the_people_of_a_task_or_project_hear_every_change(kasha, outbox):
    """Moves between sections, changes (dates, priority, name, assignee), reopening, deleting; and for projects:
    changes, archiving and the deadline."""
    from app import worker

    owner = client_for(kasha)
    olivier = staff(kasha)
    p = new_project(owner, sections=["To do", "Doing", "Done"])
    owner.put(f"/api/projects/{p['id']}/members", json={"members": [
        {"email": "aline@example.rw", "role": "owner"}, {"email": STAFF, "name": "Olivier Niyonzima", "role": "editor"},
        {"email": OTHER, "name": "Grace Ishimwe", "role": "editor"}]})
    todo, doing, done = (s["id"] for s in p["sections"])
    t = owner.post("/api/tasks", json={"name": "Print flyers", "project_id": p["id"], "assignee_email": STAFF}).json()

    def heard():
        out = sorted((m["To"], m["Subject"]) for m in outbox)
        outbox.clear()
        return out

    heard()
    owner.post(f"/api/tasks/{t['id']}/move", json={"section_id": doing})
    assert heard() == [(STAFF, "Aline Uwase moved Print flyers to Doing")]
    owner.patch(f"/api/tasks/{t['id']}", json={"due_date": "2027-03-01", "priority": "high"})
    mail = [m for m in outbox if m["To"] == STAFF][0]
    assert "Due date: no date → 01 Mar" in mail.get_content() and "Priority: none → high" in mail.get_content()
    heard()
    # Given to Grace: she is told it is hers, Olivier that it was given away; no one twice.
    owner.patch(f"/api/tasks/{t['id']}", json={"assignee_email": OTHER})
    assert heard() == [(OTHER, "Aline Uwase assigned you Print flyers"), (STAFF, "Aline Uwase gave Print flyers to Grace Ishimwe")]
    grace = staff(kasha, OTHER, "Grace Ishimwe")
    grace.post(f"/api/tasks/{t['id']}/complete", json={"completed": True})
    grace.post(f"/api/tasks/{t['id']}/complete", json={"completed": False})
    assert ("aline@example.rw", "Grace Ishimwe reopened Print flyers") in heard()
    inbox = olivier.get("/api/inbox").json()["items"]
    assert {"task_moved", "task_changed", "task_unassigned", "task_reopened"} <= {i["kind"] for i in inbox}

    owner.put(f"/api/projects/{p['id']}", json={"name": "Launch Musanze", "team_id": p["team_id"],
                                                 "due_date": (worker.today_here() + timedelta(days=1)).isoformat()})
    assert sorted(to for to, _ in heard()) == [OTHER, STAFF]
    assert worker.run_for(str(kasha.id), worker.today_here()) >= 3
    assert {(to, s) for to, s in heard() if s.startswith("Project due")} == {
        (e, "Project due tomorrow: Launch Musanze") for e in ("aline@example.rw", STAFF, OTHER)}
    owner.post(f"/api/projects/{p['id']}/archive")
    assert sorted(to for to, _ in heard()) == [OTHER, STAFF]
    owner.delete(f"/api/tasks/{t['id']}")
    assert heard() == [(OTHER, "Aline Uwase deleted Print flyers"), (STAFF, "Aline Uwase deleted Print flyers")]
    assert any(i["kind"] == "task_deleted" for i in grace.get("/api/inbox").json()["items"])


def test_analytics_of_a_project_and_reporting_across_projects(kasha):
    from app import worker

    owner = client_for(kasha)
    p = new_project(owner, sections=["To do", "Doing", "Done"])
    today = worker.today_here()
    todo, doing, done = (s["id"] for s in p["sections"])
    late = owner.post("/api/tasks", json={"name": "Late one", "project_id": p["id"], "assignee_email": STAFF, "priority": "high",
                                           "due_date": (today - timedelta(days=3)).isoformat()}).json()
    owner.post("/api/tasks", json={"name": "Later", "project_id": p["id"], "section_id": doing,
                                    "due_date": (today + timedelta(days=30)).isoformat()})
    finished = owner.post("/api/tasks", json={"name": "Finished", "project_id": p["id"], "assignee_email": STAFF}).json()
    owner.post(f"/api/tasks/{finished['id']}/complete", json={"completed": True})
    owner.post("/api/tasks", json={"name": "A subtask is not counted", "parent_id": late["id"]})

    a = owner.get(f"/api/projects/{p['id']}/analytics", params={"weeks": 8}).json()
    assert a["summary"] | {"days_to_finish": None} == {"total": 3, "done": 1, "open": 2, "overdue": 1, "due_this_week": 0,
                                                     "progress": 33, "days_to_finish": None}
    assert len(a["weeks"]) == 8 and a["finished"][-1] == 1 and a["scope"][-1] == 3 and a["work"][-1] == 1
    assert {s["name"]: (s["open"], s["done"]) for s in a["by_section"]} == {"To do": (1, 1), "Doing": (1, 0), "Done": (0, 0)}
    olivier = next(r for r in a["by_person"] if r["email"] == STAFF)
    assert (olivier["open"], olivier["overdue"], olivier["done"]) == (1, 1, 1)
    assert a["due"] == {"overdue": 1, "this_week": 0, "next_week": 0, "later": 1, "no_date": 0}
    assert next(r for r in a["by_priority"] if r["priority"] == "high")["open"] == 1

    new_project(owner, "Empty one")
    r = owner.get("/api/reporting").json()
    assert r["summary"]["total"] == 3 and [x["name"] for x in r["projects"]][0] == "Launch Musanze"
    assert {x["name"]: x["progress"] for x in r["projects"]} == {"Launch Musanze": 33, "Empty one": 0}
