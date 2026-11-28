"""The shared calendar: events, guests and answers, meetings (links or Nezal rooms), reminders, and what the
applications read."""

import re
from datetime import timedelta

import jwt
import pytest
from sqlalchemy import select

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
