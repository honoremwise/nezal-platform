"""Nezal Tasks: the starter boards, who sees and changes what, cards moving through the workflow with WIP limits,
blocking, comments and mentions, initiatives with their children, OKRs and check-ins, the analytics, and one
business never seeing another's boards."""

from datetime import date, timedelta

from .conftest import client_for

STAFF = "olivier@kasha.rw"
OTHER = "grace@kasha.rw"


def boards(c):
    spaces = c.get("/api/workspaces").json()
    return spaces[0], {b["name"]: b for b in spaces[0]["boards"]}


def leaf(board, name):
    def walk(cols):
        for col in cols:
            if col["name"] == name:
                return col
            found = walk(col.get("children", []))
            if found:
                return found
    return walk(board["columns"])


def test_a_new_business_starts_with_a_workspace_and_two_boards(kasha):
    owner = client_for(kasha)
    me = owner.get("/api/me").json()
    assert me["is_admin"] and any(a["code"] == "tasks" for a in me["applications"])
    ws, mine = boards(owner)
    assert ws["name"] == "Company" and set(mine) == {"Initiatives", "Team board"}
    team = owner.get(f"/api/boards/{mine['Team board']['id']}").json()
    assert [c["name"] for c in team["columns"]] == ["Requested", "In progress", "Done"]
    assert [c["name"] for c in team["columns"][1]["children"]] == ["Doing", "Review"]
    assert [lane["name"] for lane in team["lanes"]] == ["Standard", "Expedite"]
    assert len(team["leaf_columns"]) == 5 and team["my_role"] == "admin"
    assert {t["key"] for t in team["card_types"]} == {"task", "bug", "improvement", "request"}


def test_cards_move_through_the_workflow(kasha, outbox):
    owner = client_for(kasha)
    staff = client_for(kasha, role="member", email=STAFF, name="Olivier Niyonzima")
    _, mine = boards(staff)  # an open board: every staff member works on it
    board = staff.get(f"/api/boards/{mine['Team board']['id']}").json()
    assert board["my_role"] == "member"
    card = staff.post(f"/api/boards/{board['id']}/cards", json={
        "title": "Fix the till printer", "type_key": "bug", "priority": "high", "assignees": ["aline@example.rw"],
        "due_date": (date.today() + timedelta(days=3)).isoformat(),
        "checklist": [{"text": "Order paper"}, {"text": "Clean the head", "done": True}]}).json()
    assert card["number"] == 1 and card["column_id"] == leaf(board, "Backlog")["id"]
    assert card["checklist_total"] == 2 and card["checklist_done"] == 1
    assert [m["To"] for m in outbox] == ["aline@example.rw"]

    doing = leaf(board, "Doing")
    moved = staff.post(f"/api/cards/{card['id']}/move", json={"column_id": doing["id"], "lane_id": board["lanes"][0]["id"]}).json()
    assert moved["wip_over"] == [] and moved["card"]["started_at"] and not moved["card"]["done_at"]
    done = leaf(board, "Done")
    finished = staff.post(f"/api/cards/{card['id']}/move", json={"column_id": done["id"], "lane_id": board["lanes"][0]["id"]}).json()
    assert finished["card"]["done_at"]
    detail = owner.get(f"/api/cards/{card['id']}").json()
    assert [e["kind"] for e in detail["events"]][:3] == ["moved", "moved", "created"]
    assert detail["events"][0]["from"] == "Doing" and detail["events"][0]["to"] == "Done"
    assert staff.post(f"/api/boards/{board['id']}/cards", json={"title": "x", "type_key": "nope"}).json()["detail"]["code"] == "unknown_card_type"

    analytics = owner.get(f"/api/boards/{board['id']}/analytics", params={"days": 14}).json()
    assert analytics["summary"]["done_in_period"] == 1
    assert len(analytics["cycle"]) == 1 and analytics["flow"]


def test_wip_limits_warn_or_block(kasha):
    owner = client_for(kasha)
    _, mine = boards(owner)
    board = owner.get(f"/api/boards/{mine['Team board']['id']}").json()
    expedite = board["lanes"][1]  # WIP 2 for in-progress work
    doing = leaf(board, "Doing")
    cards = [owner.post(f"/api/boards/{board['id']}/cards", json={"title": f"Urgent {i}"}).json() for i in range(3)]
    for c in cards[:2]:
        assert owner.post(f"/api/cards/{c['id']}/move", json={"column_id": doing["id"], "lane_id": expedite["id"]}).json()["wip_over"] == []
    warned = owner.post(f"/api/cards/{cards[2]['id']}/move", json={"column_id": doing["id"], "lane_id": expedite["id"], "index": 0}).json()
    assert warned["wip_over"] == ["Expedite"]
    lane_cards = [c for c in owner.get(f"/api/boards/{board['id']}").json()["cards"] if c["lane_id"] == expedite["id"]]
    assert sorted(lane_cards, key=lambda c: c["position"])[0]["title"] == "Urgent 2"  # dropped at the top

    settings = {**{k: board[k] for k in ("name", "description")}, "wip_policy": "block", "card_types": board["card_types"]}
    assert owner.patch(f"/api/boards/{board['id']}", json=settings).json()["wip_policy"] == "block"
    fourth = owner.post(f"/api/boards/{board['id']}/cards", json={"title": "Urgent 3"}).json()
    refused = owner.post(f"/api/cards/{fourth['id']}/move", json={"column_id": doing["id"], "lane_id": expedite["id"]})
    assert refused.status_code == 409 and refused.json()["detail"] == {"code": "wip_limit", "over": ["Expedite"]}


def test_private_boards_observers_and_managers(kasha):
    owner = client_for(kasha)
    ws, mine = boards(owner)
    private = owner.post(f"/api/workspaces/{ws['id']}/boards", json={"name": "Board of directors", "is_private": True}).json()
    owner.put(f"/api/boards/{private['id']}/members", json={"members": [
        {"email": STAFF, "name": "Olivier Niyonzima", "role": "observer"}, {"email": "aline@example.rw", "role": "manager"}]})
    staff = client_for(kasha, role="member", email=STAFF, name="Olivier Niyonzima")
    other = client_for(kasha, role="member", email=OTHER, name="Grace Ishimwe")
    assert "Board of directors" in boards(staff)[1] and "Board of directors" not in boards(other)[1]
    assert other.get(f"/api/boards/{private['id']}").status_code == 404
    seen = staff.get(f"/api/boards/{private['id']}").json()
    assert seen["my_role"] == "observer"
    assert staff.post(f"/api/boards/{private['id']}/cards", json={"title": "x"}).json()["detail"]["code"] == "observers_read_only"
    # Staff may make a board of their own and manage it; not someone else's.
    own = staff.post(f"/api/workspaces/{ws['id']}/boards", json={"name": "Olivier's work"}).json()
    assert own["my_role"] == "manager"
    team = mine["Team board"]["id"]
    workflow = staff.put(f"/api/boards/{team}/workflow", json={"columns": [{"name": "Done", "stage": "done"}],
                                                              "lanes": [{"name": "All"}]})
    assert workflow.json()["detail"]["code"] == "board_managers_only"


def test_workflow_changes_keep_cards(kasha):
    owner = client_for(kasha)
    _, mine = boards(owner)
    board = owner.get(f"/api/boards/{mine['Team board']['id']}").json()
    owner.post(f"/api/boards/{board['id']}/cards", json={"title": "In the backlog"})
    cols = [{"id": board["columns"][0]["id"], "name": "To do", "stage": "requested",
             "children": [{"id": leaf(board, "Backlog")["id"], "name": "Backlog", "stage": "requested"}]},
            {"name": "Doing", "stage": "in_progress", "wip_limit": 3},
            {"id": board["columns"][2]["id"], "name": "Done", "stage": "done"}]
    lanes = [{"id": lane["id"], "name": lane["name"], "color": lane["color"]} for lane in board["lanes"]]
    changed = owner.put(f"/api/boards/{board['id']}/workflow", json={"columns": cols, "lanes": lanes}).json()
    assert [c["name"] for c in changed["columns"]] == ["To do", "Doing", "Done"]
    assert changed["columns"][0]["count"] == 1
    # The Backlog column holds a card, so it cannot go.
    cols[0]["children"] = []
    refused = owner.put(f"/api/boards/{board['id']}/workflow", json={"columns": cols, "lanes": lanes})
    assert refused.json()["detail"]["code"] == "column_has_cards"


def test_block_comment_and_mention(kasha, outbox):
    owner = client_for(kasha)
    staff = client_for(kasha, role="member", email=STAFF, name="Olivier Niyonzima")
    client_for(kasha, role="member", email=OTHER, name="Grace Ishimwe")  # known to Tasks
    _, mine = boards(owner)
    card = owner.post(f"/api/boards/{mine['Team board']['id']}/cards", json={"title": "New price tags", "assignees": [STAFF]}).json()
    outbox.clear()
    blocked = owner.post(f"/api/cards/{card['id']}/block", json={"reason": "Waiting for the printer"}).json()
    assert blocked["blocked_reason"] == "Waiting for the printer"
    assert [m["To"] for m in outbox] == [STAFF]
    outbox.clear()
    after = staff.post(f"/api/cards/{card['id']}/comments", json={"body": "<p>@Grace Ishimwe can you help?</p>"}).json()
    assert after["comments"][0]["author"] == "Olivier Niyonzima"
    assert {m["To"] for m in outbox} == {OTHER}
    assert client_for(kasha, role="member", email=OTHER, name="Grace Ishimwe").get("/api/me").json()["unread"] == 1
    assert owner.post(f"/api/cards/{card['id']}/block", json={}).json()["blocked_reason"] is None
    mine_now = staff.get("/api/my/cards").json()
    assert [c["title"] for c in mine_now] == ["New price tags"]
    assert owner.get("/api/search", params={"q": f"#{card['number']}"}).json()[0]["id"] == card["id"]


def test_initiatives_okrs_and_portfolio(kasha):
    owner = client_for(kasha)
    ws, mine = boards(owner)
    initiative = owner.post(f"/api/boards/{mine['Initiatives']['id']}/cards", json={
        "title": "Open the Musanze branch", "type_key": "initiative", "health": "at_risk",
        "due_date": (date.today() + timedelta(days=60)).isoformat()}).json()
    team = owner.get(f"/api/boards/{mine['Team board']['id']}").json()
    assert owner.get(f"/api/boards/{team['id']}/parents").json()[0]["id"] == initiative["id"]
    a = owner.post(f"/api/boards/{team['id']}/cards", json={"title": "Rent the shop", "parent_id": initiative["id"]}).json()
    owner.post(f"/api/boards/{team['id']}/cards", json={"title": "Hire staff", "parent_id": initiative["id"]})
    owner.post(f"/api/cards/{a['id']}/move", json={"column_id": leaf(team, "Done")["id"], "lane_id": team["lanes"][0]["id"]})
    detail = owner.get(f"/api/cards/{initiative['id']}").json()
    assert detail["children_total"] == 2 and detail["children_done"] == 1 and len(detail["children"]) == 2

    start = date.today().replace(day=1)
    objective = owner.post(f"/api/workspaces/{ws['id']}/objectives", json={
        "title": "Grow in the North", "period": "Q4", "start_date": start.isoformat(),
        "end_date": (start + timedelta(days=90)).isoformat(),
        "key_results": [{"title": "Sales in Musanze", "unit": "M RWF", "start_value": 0, "target_value": 60}]}).json()
    kr = objective["key_results"][0]
    assert kr["progress"] == 0 and kr["checkins"] == []
    checked = owner.post(f"/api/key-results/{kr['id']}/checkins", json={"value": 30, "note": "Half way"}).json()
    assert checked["key_results"][0]["progress"] == 50 and checked["progress"] == 50
    staff = client_for(kasha, role="member", email=STAFF)
    assert staff.post(f"/api/key-results/{kr['id']}/checkins", json={"value": 40}).json()["detail"]["code"] == "board_managers_only"

    portfolio = owner.get(f"/api/workspaces/{ws['id']}/portfolio").json()
    assert portfolio["summary"]["total"] == 1 and portfolio["summary"]["at_risk"] == 1
    assert portfolio["initiatives"][0]["progress"] == 50
    assert portfolio["finished_per_month"][-1]["cards"] == 1
    assert portfolio["objectives"][0]["title"] == "Grow in the North"


def test_one_business_never_sees_another(kasha, simba):
    k = client_for(kasha)
    s = client_for(simba, email="john@simba.rw")
    _, kb = boards(k)
    card = k.post(f"/api/boards/{kb['Team board']['id']}/cards", json={"title": "Kasha secret"}).json()
    assert s.get(f"/api/cards/{card['id']}").status_code == 404
    assert s.get(f"/api/boards/{kb['Team board']['id']}").status_code == 404
    assert all(b["name"] != "Kasha secret" for b in s.get("/api/search", params={"q": "secret"}).json())
    assert s.post(f"/api/boards/{boards(s)[1]['Team board']['id']}/cards", json={"title": "Mine"}).json()["number"] == 1
