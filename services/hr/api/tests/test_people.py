"""Reporting lines, directory, documents, checklists and tasks."""

from datetime import date, timedelta

from .conftest import client_for
from .test_hr import hire

PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF"


def test_reporting_lines_and_directory(kasha):
    c = client_for(kasha)
    boss = hire(c, "Diane", "Uwera", job_title="Manager", email="diane@kasha.rw")
    eric = hire(c, manager_id=boss["id"], email="eric@kasha.rw", national_id="1199080012345123")
    assert eric["manager"] == "Diane Uwera"
    loop = c.patch(f"/api/employees/{boss['id']}", json={"first_name": "Diane", "last_name": "Uwera",
                                                          "hire_date": "2024-01-15", "manager_id": eric["id"]})
    assert loop.json()["detail"]["code"] == "manager_loop"

    staff = client_for(kasha, role="member", email="eric@kasha.rw")
    people = staff.get("/api/directory").json()
    assert [(p["name"], p["manager"]) for p in people] == [("Diane Uwera", None), ("Eric Mugisha", "Diane Uwera")]
    assert "national_id" not in people[1] and "bank_account" not in people[1]


def test_documents(kasha, simba):
    c = client_for(kasha)
    eric = hire(c, email="eric@kasha.rw")
    up = c.post(f"/api/employees/{eric['id']}/documents", content=PDF,
                params={"name": "Signed contract", "kind": "contract", "filename": "contrat <x>.PDF", "shared": True})
    assert up.status_code == 201, up.text
    assert up.json()["filename"] == "contrat x.pdf"
    secret = c.post(f"/api/employees/{eric['id']}/documents", content=b"\x89PNG\r\n\x1a\nxxxx",
                    params={"name": "ID copy", "kind": "id", "filename": "id.png"}).json()
    bad = c.post(f"/api/employees/{eric['id']}/documents", content=b"<html><script>alert(1)</script>",
                 params={"name": "Evil", "filename": "x.pdf"})
    assert bad.status_code == 415

    got = c.get(f"/api/documents/{up.json()['id']}")
    assert got.content == PDF and got.headers["content-type"] == "application/pdf"
    assert got.headers["content-disposition"].startswith("attachment;") and got.headers["x-content-type-options"] == "nosniff"

    staff = client_for(kasha, role="member", email="eric@kasha.rw")
    assert [d["name"] for d in staff.get(f"/api/employees/{eric['id']}/documents").json()] == ["Signed contract"]
    assert staff.get(f"/api/documents/{secret['id']}").status_code == 404  # not shared with him
    assert staff.post(f"/api/employees/{eric['id']}/documents", content=PDF, params={"name": "x"}).status_code == 403
    assert client_for(simba).get(f"/api/documents/{up.json()['id']}").status_code == 404


def test_checklists_and_tasks(kasha):
    c = client_for(kasha)
    lists = c.get("/api/checklists").json()
    assert {x["kind"] for x in lists} == {"onboarding", "offboarding"}  # starter checklists
    joining = next(x for x in lists if x["kind"] == "onboarding")
    eric = hire(c, email="eric@kasha.rw")
    made = c.post(f"/api/employees/{eric['id']}/checklists", json={"checklist_id": joining["id"]})
    assert made.status_code == 201 and len(made.json()) == len(joining["items"])
    assert made.json()[0]["due_date"] == str(date(2024, 1, 15) + timedelta(days=joining["items"][0]["days"]))

    staff = client_for(kasha, role="member", email="eric@kasha.rw")
    mine = staff.get(f"/api/employees/{eric['id']}/tasks").json()
    assert mine and all(t["assignee"] == "employee" for t in mine)
    assert staff.post(f"/api/tasks/{mine[0]['id']}/done").json()["done"] is True
    hr_task = next(t for t in made.json() if t["assignee"] == "hr")
    assert staff.post(f"/api/tasks/{hr_task['id']}/done").status_code == 404

    open_ = c.get("/api/tasks").json()
    assert all(not t["done"] for t in open_) and len(open_) == len(joining["items"]) - 1
    assert c.get("/api/dashboard").json()["overdue_tasks"] == len(open_)  # hired in 2024: all late

    edited = c.put(f"/api/checklists/{joining['id']}", json={"name": "Joining", "kind": "onboarding",
                                                              "items": [{"title": "Welcome lunch", "assignee": "manager", "days": 1}]})
    assert edited.json()["items"] == [{"title": "Welcome lunch", "assignee": "manager", "days": 1}]
