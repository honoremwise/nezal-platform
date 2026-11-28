"""Files with requests: screenshots, quotations, receipts. Only accepted kinds, checked by their content; opened
only by people who may read the ticket; files on internal notes stay with the desk."""

from datetime import timedelta

from app import worker
from app.db import tenant_session
from app.models import Attachment, utcnow

from .conftest import client_for, public_client

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
PDF = b"%PDF-1.4\n%test\n"
STAFF = "olivier@kasha.rw"
AGENT = "eric@kasha.rw"


def upload(c, name, data, url="/api/files"):
    return c.post(url, content=data, headers={"X-File-Name": name, "Content-Type": "application/octet-stream"})


def ref(f):
    return {"id": f["id"], "claim": f["claim"]}


def it_desk(kasha):
    c = client_for(kasha)
    it = next(d for d in c.get("/api/desks").json() if d["name"] == "IT support")
    c.post(f"/api/desks/{it['id']}/agents", json={"email": AGENT, "name": "Eric"})
    return c, it


def test_only_real_documents_and_pictures(kasha):
    staff = client_for(kasha, role="member", email=STAFF)
    shot = upload(staff, "screen shot.png", PNG)
    assert shot.status_code == 201, shot.text
    assert {k: shot.json()[k] for k in ("name", "size", "type")} == {"name": "screen shot.png", "size": len(PNG), "type": "image/png"}
    assert upload(staff, "quote.pdf", PDF).status_code == 201
    assert upload(staff, "notes.txt", "Steps: 1. open 2. click".encode()).status_code == 201
    for name, data, code in [("tool.exe", b"MZ\x90", "file_type"), ("quote.pdf", b"MZ\x90\x00 not a pdf", "file_type"),
                             ("logo.svg", b"<svg onload=alert(1)>", "file_type"), ("page.html", b"<html>", "file_type"),
                             ("empty.png", b"", "file_empty")]:
        assert upload(staff, name, data).json()["detail"]["code"] == code, name
    big = upload(staff, "big.pdf", b"%PDF-" + b"0" * (10 * 1024 * 1024))
    assert big.status_code == 413


def test_screenshots_with_a_problem_report(kasha):
    c, it = it_desk(kasha)
    report = next(t for t in it["types"] if t["name"] == "Report a problem in a system")
    assert [f["kind"] for f in report["fields"]][-1] == "file"
    staff = client_for(kasha, role="member", email=STAFF)
    a, b = upload(staff, "before.png", PNG).json(), upload(staff, "after.png", PNG).json()
    extra = upload(staff, "log.txt", b"error 500 at 10:02").json()
    made = staff.post("/api/tickets", json={"desk_id": it["id"], "type_id": report["id"], "answers": {
        "which_system_or_page": "Nezal HR, payslips", "what_happened": "The page stays empty",
        "steps_to_make_it_happen_again": "1. Open My pay\n2. Click October", "who_is_affected": "Just me",
        "screenshots": [ref(a), ref(b)]}, "attachments": [ref(extra)]})
    assert made.status_code == 201, made.text
    t = made.json()
    shots = next(x for x in t["answers"] if x["key"] == "screenshots")
    assert [f["name"] for f in shots["value"]] == ["before.png", "after.png"]
    assert [f["name"] for f in t["messages"][0]["files"]] == ["before.png", "after.png", "log.txt"]
    # The same upload cannot be used twice, nor by someone else.
    again = staff.post("/api/tickets", json={"desk_id": it["id"], "subject": "x", "body": "y", "attachments": [ref(a)]})
    assert again.json()["detail"]["code"] == "file_unknown"
    other = client_for(kasha, role="member", email="someone@kasha.rw")
    theirs = upload(staff, "x.png", PNG).json()
    assert other.post("/api/tickets", json={"desk_id": it["id"], "subject": "x", "body": "y", "attachments": [ref(theirs)]}
                      ).json()["detail"]["code"] == "file_unknown"

    # Who may open them: the requester and the desk's agents, nobody else.
    opened = staff.get(f"/api/files/{a['id']}")
    assert opened.status_code == 200 and opened.content == PNG and opened.headers["content-type"] == "image/png"
    assert opened.headers["x-content-type-options"] == "nosniff"
    agent = client_for(kasha, role="member", email=AGENT)
    assert agent.get(f"/api/files/{extra['id']}").headers["content-disposition"].startswith("attachment")
    assert other.get(f"/api/files/{a['id']}").status_code == 404

    # A file on an internal note stays with the desk; a file sent with an answer reaches the requester.
    note_file = upload(agent, "internal.pdf", PDF).json()
    agent.post(f"/api/tickets/{t['id']}/messages", json={"body": "Server log", "internal": True, "attachments": [ref(note_file)]})
    fix = upload(agent, "fixed.png", PNG).json()
    agent.post(f"/api/tickets/{t['id']}/messages", json={"body": "", "attachments": [ref(fix)]})
    assert staff.get(f"/api/files/{note_file['id']}").status_code == 404
    assert staff.get(f"/api/files/{fix['id']}").status_code == 200
    seen = staff.get(f"/api/tickets/{t['id']}").json()
    assert [f["name"] for m in seen["messages"] for f in m["files"]][-1] == "fixed.png"
    assert all(f["name"] != "internal.pdf" for m in seen["messages"] for f in m["files"])


def test_customers_attach_through_the_help_centre(kasha):
    care = next(d for d in client_for(kasha).get("/api/desks").json() if d["name"] == "Customer care")
    web = public_client(kasha)
    photo = upload(web, "receipt.jpg", b"\xff\xd8\xff\xe0" + b"0" * 32, url="/api/public/files")
    assert photo.status_code == 201, photo.text
    sent = web.post("/api/public/tickets", json={"desk_id": care["id"], "name": "Chantal", "email": "chantal@example.rw",
                                                 "subject": "Charged twice", "body": "See the receipt.", "attachments": [ref(photo.json())]})
    assert sent.status_code == 201, sent.text
    with tenant_session(kasha.id) as db:
        token = db.query(__import__("app.models", fromlist=["Ticket"]).Ticket).one().token
    seen = web.get(f"/api/public/t/{token}").json()
    assert seen["messages"][0]["files"][0]["name"] == "receipt.jpg"
    assert web.get(f"/api/public/t/{token}/files/{photo.json()['id']}").status_code == 200
    assert web.get(f"/api/public/t/{'x' * 32}/files/{photo.json()['id']}").status_code == 404


def test_unused_uploads_go_after_a_day(kasha):
    staff = client_for(kasha, role="member", email=STAFF)
    f = upload(staff, "forgotten.png", PNG).json()
    with tenant_session(kasha.id) as db:
        db.get(Attachment, __import__("uuid").UUID(f["id"])).created_at = utcnow() - timedelta(hours=25)
        db.commit()
    worker.run_for(str(kasha.id))
    with tenant_session(kasha.id) as db:
        assert db.get(Attachment, __import__("uuid").UUID(f["id"])) is None
