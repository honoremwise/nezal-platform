"""The shared calendar: events, guests and answers, meetings (links or Nezal rooms), reminders, and what the
applications read."""

import re
from datetime import timedelta

import jwt
import pytest
from sqlalchemy import func, select

from app import calendar as cal
from app import mailer
from app.config import get_settings
from app.models import CalendarEvent, Membership, Organization, User, utcnow
from app.security import hash_password

from .conftest import PASSWORD, csrf_of, enter_code, make_user, sign_in


def colleague(db, org, email="eric@umucyo.rw", name="Eric Mugisha") -> User:
    user = User(email=email, full_name=name, password_hash=hash_password(PASSWORD), email_verified_at=utcnow())
    db.add(user)
    db.flush()
    db.add(Membership(user_id=user.id, organization_id=org.id, role="member"))
    db.commit()
    return user


def browser(client, email):
    other = type(client)(client.app, base_url=str(client.base_url))
    sign_in(other, email=email)
    enter_code(other)
    return other


def event_form(csrf, day, **changes):
    data = {"csrf": csrf, "title": "Weekly sales meeting", "day": day, "start": "10:00", "end": "10:30", "end_day": "",
            "meeting": "link", "meeting_url": "https://meet.google.com/abc-defg-hij", "remind_minutes": "15",
            "location": "Kigali office", "description": "Numbers for the week."}
    data.update(changes)
    return data


@pytest.fixture
def people(db):
    aline = make_user(db)
    org = db.scalar(select(Organization).where(Organization.name == "Umucyo Pharmacy"))
    eric = colleague(db, org)
    make_user(db, email="x@other.rw", orgs=("Other Shop",))
    return aline, eric, org


def test_events_guests_answers_and_reminders(client, db, people, monkeypatch):
    aline, eric, org = people
    sign_in(client)
    enter_code(client)
    csrf = csrf_of(client, "/calendar/new")
    day = (cal.local(utcnow()) + timedelta(days=1)).date().isoformat()
    outsider = db.scalar(select(User).where(User.email == "x@other.rw"))

    bad = client.post("/calendar/events", data=event_form(csrf, day, meeting_url="javascript:alert(1)", guests=str(eric.id)))
    assert bad.status_code == 422 and "https://" in bad.text
    assert client.post("/calendar/events", data=event_form(csrf, day, guests=str(outsider.id))).status_code == 422
    assert client.post("/calendar/events", data=event_form(csrf, day, end="09:00")).status_code == 422
    mailer.OUTBOX.clear()
    made = client.post("/calendar/events", data=event_form(csrf, day, guests=str(eric.id)), follow_redirects=False)
    assert made.status_code == 303
    event_id = re.search(r"/calendar/events/([0-9a-f-]+)", made.headers["location"]).group(1)
    invite = next(m for m in mailer.OUTBOX if m["To"] == "eric@umucyo.rw")
    assert "Weekly sales meeting" in invite["Subject"] and "https://meet.google.com/abc-defg-hij" in invite.get_content()
    assert not any(m["To"] == "aline@umucyo.rw" for m in mailer.OUTBOX)  # not to the organiser
    page = client.get(f"/calendar/events/{event_id}").text
    assert "Join · Google Meet" in page and "Eric Mugisha" in page
    assert "Weekly sales meeting" in client.get(f"/calendar?m={day[:7]}").text
    form = client.get(f"/calendar/events/{event_id}/edit").text
    assert 'name="end_day" type="date" value=""' in form  # same day: "ends on" stays empty
    assert 'id="end_day" name="end_day" type="date" value=""' in client.get("/calendar/new").text

    # Eric answers; someone from another company cannot see it.
    eric_browser = browser(client, "eric@umucyo.rw")
    eric_csrf = csrf_of(eric_browser, f"/calendar/events/{event_id}")
    eric_browser.post(f"/calendar/events/{event_id}/respond", data={"csrf": eric_csrf, "response": "yes"})
    db.expire_all()
    e = db.get(CalendarEvent, event_id)
    assert next(g for g in e.guests if g.user_id == eric.id).response == "yes"
    assert browser(client, "x@other.rw").get(f"/calendar/events/{event_id}").status_code == 404
    assert eric_browser.get(f"/calendar/events/{event_id}/edit").status_code == 404  # only the organiser changes it

    # Reminders: from 15 minutes before; one email each.
    assert cal.due(db, eric.id, org.id, e.starts_at - timedelta(minutes=16)) == []
    assert len(cal.due(db, eric.id, org.id, e.starts_at - timedelta(minutes=14))) == 1
    mailer.OUTBOX.clear()
    assert cal.send_reminders(db, e.starts_at - timedelta(minutes=10)) == 2
    assert cal.send_reminders(db, e.starts_at - timedelta(minutes=9)) == 0
    assert {m["To"] for m in mailer.OUTBOX} == {"aline@umucyo.rw", "eric@umucyo.rw"}

    # What HR, POS and Service Desk read, with the platform's key only.
    assert client.get("/internal/calendar", params={"user": str(eric.id), "org": str(org.id)}).status_code == 404
    monkeypatch.setattr(get_settings(), "internal_key", "k" * 32)
    key = {"X-Nezal-Key": "k" * 32}
    got = client.get("/internal/calendar", params={"user": str(eric.id), "org": str(org.id)}, headers=key).json()
    assert got["upcoming"][0]["title"] == "Weekly sales meeting" and got["upcoming"][0]["meeting"] == "Google Meet"
    assert got["upcoming"][0]["join_url"] == "https://meet.google.com/abc-defg-hij" and got["due"] == []
    assert client.get("/internal/calendar", params={"user": str(eric.id), "org": str(org.id)},
                      headers={"X-Nezal-Key": "wrong"}).status_code == 404
    client.post("/internal/calendar/seen", params={"user": str(eric.id), "event": event_id}, headers=key)
    db.expire_all()
    assert next(g for g in db.get(CalendarEvent, event_id).guests if g.user_id == eric.id).seen_at is not None

    # A new time: guests are told, asked again, and reminded again.
    mailer.OUTBOX.clear()
    client.post(f"/calendar/events/{event_id}", data=event_form(csrf, day, start="11:00", end="12:00", guests=str(eric.id)))
    db.expire_all()
    g = next(g for g in db.get(CalendarEvent, event_id).guests if g.user_id == eric.id)
    assert g.response == "pending" and g.reminded_at is None and g.seen_at is None
    assert any(m["Subject"].startswith("Changed: Weekly sales meeting") for m in mailer.OUTBOX)
    client.post(f"/calendar/events/{event_id}/cancel", data={"csrf": csrf})
    assert any(m["Subject"].startswith("Cancelled: Weekly sales meeting") for m in mailer.OUTBOX)
    assert "Weekly sales meeting" not in client.get(f"/calendar?m={day[:7]}").text


def test_nezal_meeting_rooms(client, db, people, monkeypatch):
    aline, eric, org = people
    sign_in(client)
    enter_code(client)
    assert 'value="nezal"' not in client.get("/calendar/new").text  # no meeting server set
    monkeypatch.setattr(get_settings(), "meet_url", "https://meet.example.rw")
    monkeypatch.setattr(get_settings(), "meet_app_secret", "s" * 32)
    csrf = csrf_of(client, "/calendar/new")
    start = cal.local(utcnow() + timedelta(minutes=5))
    end = start + timedelta(minutes=30)
    made = client.post("/calendar/events", data=event_form(csrf, start.date().isoformat(), start=f"{start:%H:%M}",
                                                            end=f"{end:%H:%M}", end_day=end.date().isoformat(),
                                                            meeting="nezal", meeting_url="", guests=str(eric.id)),
                       follow_redirects=False)
    event_id = made.headers["location"].split("/")[-1].split("?")[0]
    e = db.get(CalendarEvent, event_id)
    assert e.meeting == "nezal" and e.meeting_url is None
    room = client.get(f"/meet/{event_id}")
    assert room.status_code == 200 and "https://meet.example.rw/external_api.js" in room.text
    token = re.search(r'data-jwt="([^"]+)"', room.text).group(1)
    claims = jwt.decode(token, "s" * 32, algorithms=["HS256"], audience="nezal")
    assert claims["room"] == e.room and claims["moderator"] is True and claims["context"]["user"]["email"] == "aline@umucyo.rw"
    eric_room = browser(client, "eric@umucyo.rw").get(f"/meet/{event_id}").text
    eric_claims = jwt.decode(re.search(r'data-jwt="([^"]+)"', eric_room).group(1), "s" * 32, algorithms=["HS256"], audience="nezal")
    assert eric_claims["moderator"] is False
    assert browser(client, "x@other.rw").get(f"/meet/{event_id}").status_code == 404


def test_events_from_the_applications_and_the_company_time_zone(client, db, people, monkeypatch):
    aline, eric, org = people
    monkeypatch.setattr(get_settings(), "internal_key", "k" * 32)
    key = {"X-Nezal-Key": "k" * 32}
    leave = {"org": str(org.id), "user": str(eric.id), "source": "hr", "key": "leave:123", "title": "Annual leave",
             "first_day": "2030-03-02", "last_day": "2030-03-04", "link": "http://hr.umucyo.localhost/leave"}
    assert client.post("/internal/calendar/items", json=leave).status_code == 404  # the platform's key only
    assert client.post("/internal/calendar/items", json=leave, headers=key).status_code == 200
    e = db.scalar(select(CalendarEvent).where(CalendarEvent.source == "hr"))
    assert e.all_day and cal.show_when(e) == "Sat 02/03/2030 – Mon 04/03/2030"
    assert cal.local(e.starts_at, cal.zone_of(org)).hour == 0  # midnight in Kigali
    # Again with new days: the same event moves; nobody but Eric sees it, and it cannot be changed here.
    client.post("/internal/calendar/items", json={**leave, "last_day": "2030-03-05"}, headers=key)
    db.expire_all()
    assert db.scalar(select(func.count()).select_from(CalendarEvent).where(CalendarEvent.source == "hr")) == 1
    sign_in(client)
    enter_code(client)
    assert client.get(f"/calendar/events/{e.id}").status_code == 404  # Aline is not a guest
    eric_browser = browser(client, "eric@umucyo.rw")
    page = eric_browser.get(f"/calendar/events/{e.id}").text
    assert "From Nezal HR" in page and "Are you coming?" not in page and "/edit" not in page
    assert eric_browser.get(f"/calendar/events/{e.id}/edit").status_code == 404
    deadline = {"org": str(org.id), "user": str(eric.id), "source": "desk", "key": "ticket:9", "title": "Due: #000009",
                "starts_at": "2030-03-06T07:00:00+00:00", "ends_at": "2030-03-06T07:30:00+00:00", "remind_minutes": 60}
    assert client.post("/internal/calendar/items", json=deadline, headers=key).status_code == 200
    assert client.delete("/internal/calendar/items", params={"org": str(org.id), "source": "hr", "key": "leave:123"},
                         headers=key).json()["removed"] is True
    db.expire_all()
    assert db.scalar(select(func.count()).select_from(CalendarEvent).where(CalendarEvent.source == "hr")) == 0

    # Another time zone: times are entered and shown in it.
    org.timezone = "Africa/Lagos"
    db.commit()
    d = db.scalar(select(CalendarEvent).where(CalendarEvent.source == "desk"))
    assert cal.show_when(d).endswith("08:00–08:30")  # 07:00 UTC is 08:00 in Lagos


def test_certificates_only_for_known_names(client, db, people):
    base = get_settings().base_domain
    assert client.get("/internal/tls-allowed", params={"domain": f"account.{base}"}).status_code == 200
    slug = people[2].slug
    assert client.get("/internal/tls-allowed", params={"domain": f"hr.{slug}.{base}"}).status_code == 200
    for wrong in (f"hr.nobody.{base}", f"evil.{slug}.{base}", "account.example.com", f"a.b.hr.{slug}.{base}"):
        assert client.get("/internal/tls-allowed", params={"domain": wrong}).status_code == 404, wrong


def test_reminders_on_devices(client, db, people, monkeypatch):
    from app import push
    from app.models import PushDevice

    aline, eric, org = people
    sign_in(client)
    enter_code(client)
    assert "self.addEventListener('push'" in client.get("/sw.js").text
    csrf = csrf_of(client, "/calendar/new")  # the page script sends the same token as a header
    device = {"endpoint": "https://push.example.com/abc", "keys": {"p256dh": "BPk", "auth": "xyz"}}
    assert client.post("/calendar/push", json=device, headers={"X-CSRF-Token": csrf}).status_code == 422  # no keys set
    public, private = push.new_keys()
    monkeypatch.setattr(get_settings(), "push_public_key", public)
    monkeypatch.setattr(get_settings(), "push_private_key", private)
    assert f'data-push-key="{public}"' in client.get("/calendar").text
    assert client.post("/calendar/push", json={**device, "endpoint": "http://plain.example"},
                       headers={"X-CSRF-Token": csrf}).status_code == 422
    assert client.post("/calendar/push", json=device, headers={"X-CSRF-Token": csrf}).status_code == 200
    assert db.scalar(select(func.count()).select_from(PushDevice)) == 1

    sent = []
    import pywebpush

    monkeypatch.setattr(pywebpush, "webpush", lambda **kw: sent.append(kw))
    day = (cal.local(utcnow()) + timedelta(days=1)).date().isoformat()
    client.post("/calendar/events", data=event_form(csrf, day, guests=str(eric.id)))
    e = db.scalar(select(CalendarEvent).where(CalendarEvent.title == "Weekly sales meeting"))
    cal.send_reminders(db, e.starts_at - timedelta(minutes=10))
    assert len(sent) == 1 and sent[0]["subscription_info"]["endpoint"] == "https://push.example.com/abc"
    assert '"title": "Weekly sales meeting"' in sent[0]["data"] and "meet.google.com" in sent[0]["data"]


def test_closing_a_reminder_on_the_calendar_page(client, db, people):
    aline, eric, org = people
    sign_in(client)
    enter_code(client)
    start = cal.local(utcnow() + timedelta(minutes=5))
    end = start + timedelta(minutes=30)
    csrf = csrf_of(client, "/calendar/new")
    client.post("/calendar/events", data=event_form(csrf, start.date().isoformat(), start=f"{start:%H:%M}", end=f"{end:%H:%M}",
                                                    end_day=end.date().isoformat(), remind_minutes="10"))
    due = client.get("/calendar/due").json()["due"]
    assert len(due) == 1 and due[0]["seen"] is False
    token = re.search(r'data-csrf="([^"]+)"', client.get("/calendar").text).group(1)  # what the page script sends
    assert client.post(f"/calendar/due/{due[0]['id']}/seen", headers={"X-CSRF-Token": token}).status_code == 200
    assert client.get("/calendar/due").json()["due"][0]["seen"] is True


def test_owners_set_the_time_zone(client, db, people):
    aline, eric, org = people
    sign_in(client)
    enter_code(client)
    csrf = csrf_of(client, "/team")
    assert client.post("/team/timezone", data={"csrf": csrf, "timezone": "Mars/Olympus"}).status_code == 400
    assert client.post("/team/timezone", data={"csrf": csrf, "timezone": "Africa/Nairobi"}, follow_redirects=False).status_code == 303
    db.expire_all()
    assert db.get(Organization, org.id).timezone == "Africa/Nairobi"
    assert "Africa/Nairobi" in client.get("/calendar/new").text  # "Times are in ... (Africa/Nairobi)"


def test_installable_on_phones(client):
    m = client.get("/manifest.webmanifest")
    assert m.headers["content-type"].startswith("application/manifest+json")
    assert m.json()["start_url"] == "/calendar" and {i["sizes"] for i in m.json()["icons"]} == {"192x192", "512x512"}
    assert client.get("/static/icons/icon-512.png").status_code == 200
    page = client.get("/login").text
    assert 'rel="manifest"' in page and 'rel="apple-touch-icon"' in page


def test_the_public_page(client):
    page = client.get("/welcome")
    assert page.status_code == 200
    for text in ("Pay your people", "Nezal HR", "Nezal POS", "Nezal Service Desk", "Nezal Campus", "app=campus", "/request-access", "Questions"):
        assert text in page.text, text
    assert client.get("/static/landing.css").status_code == 200
