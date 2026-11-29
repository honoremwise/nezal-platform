"""Customers: the help centre (articles and the contact form), the ticket link they get by email, and email
coming in to a desk's address."""

from .conftest import client_for, public_client

CUSTOMER = "chantal@example.rw"


def care(kasha):
    return next(d for d in client_for(kasha).get("/api/desks").json() if d["name"] == "Customer care")


def test_help_centre_articles(kasha):
    c = client_for(kasha)
    for title, audience, status in [("Opening hours", "customers", "published"), ("Wi-Fi password", "staff", "published"),
                                    ("Refunds", "all", "draft")]:
        assert c.post("/api/articles", json={"title": title, "body": f"About {title}.", "audience": audience,
                                             "status": status}).status_code == 201
    web = public_client(kasha)
    shown = web.get("/api/public/help").json()
    assert [a["title"] for a in shown["articles"]] == ["Opening hours"] and shown["desks"][0]["name"] == "Customer care"
    one = web.get(f"/api/public/articles/{shown['articles'][0]['id']}").json()
    assert one["body"] == "<p>About Opening hours.</p>"  # plain text is shown as a paragraph
    staff = client_for(kasha, role="member", email="olivier@kasha.rw")
    assert [a["title"] for a in staff.get("/api/articles").json()] == ["Wi-Fi password"]
    assert staff.post("/api/articles", json={"title": "x", "body": "y"}).json()["detail"]["code"] == "agents_only"
    c.put("/api/settings", json={"portal_enabled": False, "auto_close_days": 3})
    assert web.get("/api/public/help").status_code == 404


def test_contact_form_link_and_rating(kasha, outbox):
    desk = care(kasha)
    client_for(kasha).post(f"/api/desks/{desk['id']}/agents", json={"email": "care@kasha.rw", "name": "Jeannette"})
    web = public_client(kasha)
    sent = web.post("/api/public/tickets", json={"desk_id": desk["id"], "name": "Chantal Uwimana", "email": CUSTOMER,
                                                 "subject": "Charged twice", "body": "MoMo took 12,400 twice."})
    assert sent.status_code == 201, sent.text
    mail = next(m for m in outbox if m["To"] == CUSTOMER)
    link = next(line for line in mail.get_content().splitlines() if "/t/" in line)
    token = link.rsplit("/t/", 1)[1].strip()
    seen = web.get(f"/api/public/t/{token}").json()
    assert seen["subject"] == "Charged twice" and seen["status"] == "new"
    assert web.get("/api/public/t/not-a-real-token-at-all-xx").status_code == 404

    agent = client_for(kasha, role="member", email="care@kasha.rw", name="Jeannette")
    t = agent.get("/api/tickets").json()["tickets"][0]
    agent.post(f"/api/tickets/{t['id']}/messages", json={"body": "We refunded it."})
    agent.post(f"/api/tickets/{t['id']}/messages", json={"body": "Refund ref 99", "internal": True})
    seen = web.get(f"/api/public/t/{token}").json()
    assert [m["body"] for m in seen["messages"]] == ["MoMo took 12,400 twice.", "We refunded it."]
    agent.patch(f"/api/tickets/{t['id']}", json={"status": "resolved"})
    assert web.post(f"/api/public/t/{token}/rate", json={"rating": 5}).json()["rating"] == 5


def test_robots_and_floods_are_kept_out(kasha):
    desk = care(kasha)
    web = public_client(kasha)
    body = {"desk_id": desk["id"], "name": "Bot", "email": "bot@example.rw", "subject": "Hi", "body": "Buy now"}
    assert web.post("/api/public/tickets", json={**body, "website": "http://spam"}).json() == {"ok": True}
    assert client_for(kasha).get("/api/tickets").json()["tickets"] == []  # nothing was made
    for _ in range(5):
        assert web.post("/api/public/tickets", json={**body, "name": "Real person"}).status_code == 201
    assert web.post("/api/public/tickets", json=body).status_code == 429
    it = next(d for d in client_for(kasha).get("/api/desks").json() if d["name"] == "IT support")
    assert web.post("/api/public/tickets", json={**body, "desk_id": it["id"]}).json()["detail"]["field"] == "desk_id"


def test_email_in_makes_tickets_and_replies(kasha):
    desk = next(d for d in client_for(kasha).get("/api/desks").json() if d["name"] == "Customer care")
    path = "/api/inbound/email/" + desk["inbound_url"].rsplit("/", 1)[1]
    web = public_client(kasha)
    first = web.post(path, json={"from": "Didier Kamanzi <didier@example.rw>", "subject": "Fwd: Delivery late",
                                 "text": "My order did not arrive."}).json()
    assert first == {"ticket": 1, "added": False}
    again = web.post(path, json={"from": "didier@example.rw", "subject": "Re: [#1] We received your request",
                                 "text": "Any news?\n\nOn Mon, Nezal wrote:\n> We received your request"}).json()
    assert again == {"ticket": 1, "added": True}
    stranger = web.post(path, json={"from": "x@example.rw", "subject": "Re: [#1] hello", "text": "let me in"}).json()
    assert stranger["added"] is False and stranger["ticket"] == 2  # not theirs: a new ticket, not a reply on #1
    c = client_for(kasha)
    t = c.get("/api/tickets").json()["tickets"]
    one = c.get(f"/api/tickets/{next(x['id'] for x in t if x['number'] == 1)}").json()
    assert one["subject"] == "Delivery late" and one["source"] == "email"
    assert [m["body"] for m in one["messages"] if m["kind"] == "reply"] == ["My order did not arrive.", "Any news?"]
    assert web.post("/api/inbound/email/wrong-token-wrong-token", json={"from": "a@b.rw", "text": "x"}).status_code == 404


PNG = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="


def test_articles_keep_formatting_but_nothing_dangerous(kasha):
    c = client_for(kasha)
    body = ('<h3>Refunds</h3><p>Within <strong>7 days</strong>.<script>alert(1)</script></p>'
            '<ul><li>Bring the receipt</li></ul><p><a href="javascript:alert(1)">x</a><img src="/api/files/00000000-0000-0000-0000-000000000000"></p>')
    a = c.post("/api/articles", json={"title": "Refunds", "body": body, "audience": "all", "status": "published"}).json()
    assert "<strong>7 days</strong>" in a["body"] and "<ul><li>Bring the receipt</li></ul>" in a["body"]
    assert "script" not in a["body"] and "javascript" not in a["body"] and "<img" not in a["body"]
    assert a["summary"].startswith("Refunds\nWithin 7 days.")
    empty = c.post("/api/articles", json={"title": "Empty", "body": "<p><br></p>"})
    assert empty.json()["detail"]["code"] == "invalid"
    # Pictures kept inside the text stay; pictures from other sites and SVG (which can hold scripts) go.
    with_pictures = (f'<p>See the form:</p><img src="{PNG}" alt="form"><img src="https://tracker.example/p.png">'
                     '<img src="data:image/svg+xml;base64,PHN2Zz48L3N2Zz4=">')
    b = c.post("/api/articles", json={"title": "Forms", "body": with_pictures, "audience": "all", "status": "published"}).json()
    assert b["body"].count("<img") == 1 and PNG in b["body"] and "tracker" not in b["body"] and "svg" not in b["body"]
    assert b["summary"] == "See the form:"

