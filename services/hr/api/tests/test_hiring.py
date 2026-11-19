"""Job openings, the public careers page, applicants and hiring."""

import base64

from fastapi.testclient import TestClient

from app.main import app

from .conftest import client_for

PDF = b"%PDF-1.4\n%%EOF"


def public(slug="kasha") -> TestClient:
    return TestClient(app, base_url=f"http://hr.{slug}.localhost")


def test_careers_applicants_and_hiring(kasha, simba):
    c = client_for(kasha)
    client_for(simba)  # another business, to be sure nothing leaks
    sales = c.post("/api/departments", json={"name": "Sales"}).json()
    job = c.post("/api/jobs", json={"title": "Cashier", "department_id": sales["id"], "location": "Kigali",
                                    "description": "Serve customers at the till.", "status": "open"}).json()
    draft = c.post("/api/jobs", json={"title": "Driver", "description": "Deliveries."}).json()
    assert draft["status"] == "draft"

    listed = public().get("/api/public/jobs").json()
    assert listed["business"] == "Kasha Rwanda" and [j["title"] for j in listed["jobs"]] == ["Cashier"]
    assert public("simba").get("/api/public/jobs").json()["jobs"] == []
    assert public("nobody").get("/api/public/jobs").status_code == 404

    form = {"first_name": "Grace", "last_name": "Ingabire", "email": "Grace@Example.rw", "phone": "0788000111",
            "message": "I worked two years at a supermarket.", "cv_filename": "cv.pdf",
            "cv_base64": base64.b64encode(PDF).decode()}
    assert public().post(f"/api/public/jobs/{job['id']}/apply", json=form).status_code == 201
    again = public().post(f"/api/public/jobs/{job['id']}/apply", json=form)
    assert again.status_code == 409 and again.json()["detail"]["code"] == "already_applied"
    assert public().post(f"/api/public/jobs/{draft['id']}/apply", json=form).status_code == 404
    bad_cv = {**form, "email": "x@example.rw", "cv_base64": base64.b64encode(b"<html>").decode()}
    assert public().post(f"/api/public/jobs/{job['id']}/apply", json=bad_cv).status_code == 415
    robot = {**form, "email": "robot@example.rw", "website": "http://spam"}
    assert public().post(f"/api/public/jobs/{job['id']}/apply", json=robot).status_code == 201

    applicants = c.get(f"/api/jobs/{job['id']}/applicants").json()
    assert [(a["name"], a["source"], a["has_cv"]) for a in applicants] == [("Grace Ingabire", "careers", True)]
    grace = applicants[0]
    assert c.get(f"/api/applicants/{grace['id']}/cv").content == PDF
    moved = c.post(f"/api/applicants/{grace['id']}", json={"stage": "interview", "rating": 4, "note": "Good attitude"}).json()
    assert (moved["stage"], moved["rating"]) == ("interview", 4)
    assert [n["text"] for n in moved["notes"]] == ["Stage: new → interview", "Good attitude"]
    assert c.get("/api/jobs").json()[0]["applicants"] == {"interview": 1}

    joining = next(x for x in c.get("/api/checklists").json() if x["kind"] == "onboarding")
    hired = c.post(f"/api/applicants/{grace['id']}/hire", json={"hire_date": "2026-12-01", "checklist_id": joining["id"]})
    assert hired.status_code == 200, hired.text
    employee = c.get(f"/api/employees/{hired.json()['employee_id']}").json()
    assert (employee["full_name"], employee["department"], employee["job_title"], employee["email"]) == (
        "Grace Ingabire", "Sales", "Cashier", "grace@example.rw")
    assert len(c.get(f"/api/employees/{employee['id']}/tasks").json()) == len(joining["items"])
    assert c.post(f"/api/applicants/{grace['id']}/hire", json={"hire_date": "2026-12-01"}).status_code == 409

    # Staff and other businesses see none of it.
    assert client_for(kasha, role="member").get("/api/jobs").status_code == 403
    assert client_for(simba).get(f"/api/applicants/{grace['id']}").status_code == 404
