"""Formatted text from the rich text editor: cleaned before it is kept, plain in emails."""

from app.richtext import clean, plain

from .conftest import client_for
from .test_files import PNG, ref, upload

FILE = "/api/files/0b0f7a3e-5c55-4f0a-9d2b-2b6a1f0c7e11"


def test_only_plain_formatting_survives():
    dirty = ('<p onclick="x()">Hi <b>there</b><script>alert(1)</script></p><img src="x" onerror="alert(1)">'
             '<img src="https://tracker.example/p.gif"><img src="' + FILE + '" alt="screen"><a href="javascript:alert(1)">bad</a>'
             '<a href="https://nezal.rw">ok</a><style>p{}</style><iframe src="https://x"></iframe><ul><li>one</li></ul>')
    out = clean(dirty)
    for gone in ("onclick", "script", "onerror", "tracker.example", "javascript:", "<style", "<iframe"):
        assert gone not in out, gone
    assert "<b>there</b>" in out and f'<img src="{FILE}" alt="screen">' in out and "<li>one</li>" in out
    assert 'href="https://nezal.rw"' in out and 'rel="noopener noreferrer"' in out
    assert plain("<p>Steps:</p><ol><li>Open</li><li>Click</li></ol><p>A &amp; B<br>end</p>") == "Steps:\n• Open\n• Click\nA & B\nend"


def test_formatted_requests_and_answers(kasha, outbox):
    c = client_for(kasha)
    it = next(d for d in c.get("/api/desks").json() if d["name"] == "IT support")
    c.post(f"/api/desks/{it['id']}/agents", json={"email": "eric@kasha.rw", "name": "Eric"})
    report = next(t for t in it["types"] if t["name"] == "Report a problem in a system")
    staff = client_for(kasha, role="member", email="olivier@kasha.rw")
    shot = upload(staff, "inline.png", PNG).json()
    made = staff.post("/api/tickets", json={"desk_id": it["id"], "type_id": report["id"], "format": "html",
                                            "body": f'<p>See <img src="/api/files/{shot["id"]}"></p><script>x</script>',
                                            "attachments": [ref(shot)], "answers": {
        "which_system_or_page": "HR", "what_happened": "<p><b>Empty</b> page</p>", "who_is_affected": "Just me",
        "steps_to_make_it_happen_again": "<ol><li>Open</li><li>Click</li></ol><img src=x onerror=alert(1)>"}})
    assert made.status_code == 201, made.text
    t = made.json()
    steps = next(a for a in t["answers"] if a["key"] == "steps_to_make_it_happen_again")
    assert steps["format"] == "html" and steps["value"] == "<ol><li>Open</li><li>Click</li></ol>"
    first = t["messages"][0]
    assert first["format"] == "html" and f'/api/files/{shot["id"]}' in first["body"] and "script" not in first["body"]
    empty = staff.post("/api/tickets", json={"desk_id": it["id"], "type_id": report["id"], "format": "html", "answers": {
        "which_system_or_page": "HR", "what_happened": "<p> </p>", "who_is_affected": "Just me",
        "steps_to_make_it_happen_again": "<p>1</p>"}})
    assert empty.json()["detail"] == {"code": "answer_required", "field": "answers.what_happened"}

    outbox.clear()
    agent = client_for(kasha, role="member", email="eric@kasha.rw", name="Eric")
    r = agent.post(f"/api/tickets/{t['id']}/messages", json={"format": "html", "body": "<p>Fixed. <b>Reload</b> the page.</p>"})
    assert r.json()["messages"][-1]["format"] == "html"
    mail = next(m for m in outbox if m["To"] == "olivier@kasha.rw")
    assert "Fixed. Reload the page." in mail.get_content() and "<b>" not in mail.get_content()
    assert agent.post(f"/api/tickets/{t['id']}/messages", json={"format": "html", "body": "<p><br></p>"}).json()["detail"]["code"] == "body_required"
