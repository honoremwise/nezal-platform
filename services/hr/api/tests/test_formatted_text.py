"""Formatted text (job adverts, news, descriptions): kept clean, shown formatted, sent as plain words."""

from app import richtext

from .conftest import client_for
from .test_hiring import public

PNG = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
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


def test_pictures_inside_the_text_are_kept_and_others_removed(kasha):
    c = client_for(kasha)
    body = (f'<p>Our shop:</p><img src="{PNG}" alt="shop" onerror="x()"><img src="https://tracker.example/p.png">'
            '<img src="data:image/svg+xml;base64,PHN2Zz48L3N2Zz4="><a href="data:text/html,x">x</a>')
    job = c.post("/api/jobs", json={"title": "Baker", "description": body, "status": "open"}).json()
    seen = public().get("/api/public/jobs").json()["jobs"][0]["description"]
    assert seen == job["description"] and seen.count("<img") == 1 and PNG in seen
    assert all(bad not in seen for bad in ("tracker", "svg", "onerror", "data:text"))
    only_picture = c.post("/api/announcements", json={"title": "Photo", "body": f'<p><img src="{PNG}"></p>', "email": False})
    assert only_picture.status_code in (200, 201)



def test_a_shared_job_link_has_a_preview_then_opens_the_job(kasha):
    c = client_for(kasha)
    body = f'<p>Bake <strong>bread</strong> & "cakes" <script>x</script></p><img src="{PNG}" alt="oven">'
    job = c.post("/api/jobs", json={"title": "Baker & co", "description": body, "status": "open"}).json()
    page = public().get(f"/api/public/jobs/{job['id']}/share", follow_redirects=False)
    assert page.status_code == 200 and page.headers["content-type"].startswith("text/html")
    text = page.text
    assert '<meta property="og:title" content="Baker &amp; co – Kasha Rwanda">' in text
    assert '<meta property="og:description" content="Bake bread &amp; &quot;cakes&quot;">' in text
    assert f'/careers#job-{job["id"]}' in text and "<script" not in text
    assert f'og:image" content="http://hr.kasha.localhost/api/public/jobs/{job["id"]}/picture"' in text
    picture = public().get(f"/api/public/jobs/{job['id']}/picture")
    assert picture.status_code == 200 and picture.headers["content-type"] == "image/png" and picture.content[:4] == b"\x89PNG"
    # A draft or unknown job is not previewed: the link falls back to the careers page.
    draft = c.post("/api/jobs", json={"title": "Secret", "description": "<p>Not yet.</p>"}).json()
    hidden = public().get(f"/api/public/jobs/{draft['id']}/share", follow_redirects=False)
    assert hidden.status_code == 302 and hidden.headers["location"].endswith("/careers")
    assert public().get(f"/api/public/jobs/{draft['id']}/picture").status_code == 404
    assert public().get("/api/public/jobs/not-a-uuid/share", follow_redirects=False).status_code == 302
