"""Formatted text (job adverts, news, descriptions): kept clean, shown formatted, sent as plain words."""

from app import richtext

from .conftest import client_for
from .test_hiring import public

DANGEROUS = '<p>Hello <strong>team</strong><script>alert(1)</script></p><p><a href="javascript:alert(1)" onclick="x()">x</a></p>'


def test_cleaning_and_plain_words():
    cleaned = richtext.clean(DANGEROUS + '<img src="https://tracker.example/p.png"><ul><li>One</li></ul>')
    assert "<strong>team</strong>" in cleaned and "<ul><li>One</li></ul>" in cleaned
    assert all(bad not in cleaned for bad in ("script", "javascript", "onclick", "<img"))
    assert richtext.plain("<h3>Hours</h3><p>Mon–Fri</p><ul><li>8:00</li><li>17:00</li></ul>") == "Hours\nMon–Fri\n• 8:00\n• 17:00"
    assert richtext.show("Line one\nLine two") == "<p>Line one</p><p>Line two</p>"  # written before formatting existed
    assert richtext.is_empty("<p><br></p>") and not richtext.is_empty("<p>x</p>")


def test_job_adverts_are_formatted_and_cleaned_on_the_careers_page(kasha):
    c = client_for(kasha)
    body = '<h3>About the job</h3><p>Serve customers at the <strong>till</strong>.</p><ul><li>Kigali</li></ul>' + DANGEROUS
    job = c.post("/api/jobs", json={"title": "Cashier", "description": body, "status": "open"}).json()
    seen = public().get("/api/public/jobs").json()["jobs"][0]["description"]
    assert "<strong>till</strong>" in seen and "<ul><li>Kigali</li></ul>" in seen and "script" not in seen
    assert job["description"] == seen
    empty = c.post("/api/jobs", json={"title": "Driver", "description": "<p><br></p>"})
    assert empty.status_code == 422


def test_news_and_descriptions(kasha):
    c = client_for(kasha)
    c.post("/api/announcements", json={"title": "Umuganda", "body": "<p>Shop opens at <strong>11:00</strong>.</p>", "email": False})
    assert c.get("/api/announcements").json()[0]["body"] == "<p>Shop opens at <strong>11:00</strong>.</p>"
    blank = c.post("/api/announcements", json={"title": "Blank", "body": "<p> </p>", "email": False})
    assert blank.status_code == 422
    d = c.post("/api/departments", json={"name": "Sales", "description": "<p>Sells <em>everything</em>.</p>"}).json()
    assert d["description"] == "<p>Sells <em>everything</em>.</p>"
    long = c.post("/api/departments", json={"name": "Long", "description": "<p>" + "x" * 600 + "</p>"})
    assert long.json()["detail"]["code"] == "too_long"
