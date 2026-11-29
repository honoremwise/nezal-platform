"""The shared Nezal calendar: events in a company, their guests and answers, a meeting to join, and reminders.

Times are entered and shown in Nezal's time zone (admin_timezone, Kigali by default) and kept in UTC.
An event's meeting is either a private room on Nezal's own meeting server (Jitsi, when configured: people are
let in with a short-lived signed token, so only guests can join) or a Google Meet, Zoom or Teams link.

Reminders go out `remind_minutes` before the start: an email (once, by the calendar worker), and in every
Nezal application a bell notice and a browser pop-up until the person closes it.
"""

import secrets
import uuid
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from urllib.parse import urlparse

import jwt
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import i18n, mailer, push
from zoneinfo import ZoneInfo, available_timezones

from .billing import _tz
from .config import get_settings
from .models import CalendarEvent, EventGuest, Membership, Organization, User, utcnow

REMINDERS = (0, 5, 10, 15, 30, 60, 1440)  # minutes before; 0 = no reminder
LONGEST = timedelta(days=7)
KNOWN_MEETING_HOSTS = {"meet.google.com": "Google Meet", "zoom.us": "Zoom", "teams.microsoft.com": "Microsoft Teams",
                       "teams.live.com": "Microsoft Teams"}


class Invalid(ValueError):
    """A field is wrong; its name is the message (the page shows the matching text)."""


def meet_enabled() -> bool:
    s = get_settings()
    return bool(s.meet_url and s.meet_app_secret)


# ---------- time ----------

ZONES = sorted(z for z in available_timezones() if "/" in z and not z.startswith(("Etc/", "SystemV/", "posix/", "right/")))


def zone_of(org: Organization | None) -> ZoneInfo:
    """The company's time zone (Kigali when not set or unknown)."""
    try:
        return ZoneInfo(org.timezone) if org is not None and org.timezone else _tz()
    except (KeyError, ValueError):
        return _tz()


def local(moment: datetime, zone: ZoneInfo | None = None) -> datetime:
    return moment.astimezone(zone or _tz())


def from_local(day: str, at: str, zone: ZoneInfo | None = None) -> datetime:
    try:
        return datetime.combine(date.fromisoformat(day), time.fromisoformat(at), tzinfo=zone or _tz())
    except ValueError as exc:
        raise Invalid("when") from exc


def show_when(e: CalendarEvent, lang: str = "en") -> str:
    zone = zone_of(e.organization)
    start, end = local(e.starts_at, zone), local(e.ends_at, zone)
    day = start.strftime("%a %d/%m/%Y")
    if e.all_day:
        last = local(e.ends_at - timedelta(seconds=1), zone)
        return day if last.date() == start.date() else f"{day} – {last.strftime('%a %d/%m/%Y')}"
    if start.date() == end.date():
        return f"{day}, {start:%H:%M}–{end:%H:%M}"
    return f"{day} {start:%H:%M} – {end.strftime('%a %d/%m/%Y %H:%M')}"


# ---------- who ----------

def colleagues(db: Session, org_id: uuid.UUID) -> list[User]:
    return list(db.scalars(
        select(User).join(Membership, Membership.user_id == User.id)
        .where(Membership.organization_id == org_id, Membership.role != "student", User.is_active.is_(True))
        .order_by(User.full_name)
    ).all())


def guest_of(e: CalendarEvent, user: User) -> EventGuest | None:
    return next((g for g in e.guests if g.user_id == user.id), None)


def mine(db: Session, user_id: uuid.UUID, org_id: uuid.UUID, start: datetime, end: datetime,
         cancelled: bool = False) -> list[tuple[CalendarEvent, EventGuest]]:
    """Events this person is invited to that overlap [start, end)."""
    query = (select(CalendarEvent, EventGuest).join(EventGuest, EventGuest.event_id == CalendarEvent.id)
             .where(EventGuest.user_id == user_id, CalendarEvent.organization_id == org_id,
                    CalendarEvent.starts_at < end, CalendarEvent.ends_at > start)
             .order_by(CalendarEvent.starts_at))
    if not cancelled:
        query = query.where(CalendarEvent.cancelled_at.is_(None))
    return [(e, g) for e, g in db.execute(query).all()]


# ---------- saving ----------

@dataclass
class EventIn:
    title: str
    day: str
    start: str
    end: str
    description: str = ""
    location: str = ""
    meeting: str = "none"
    meeting_url: str = ""
    remind_minutes: int = 10
    guests: tuple[uuid.UUID, ...] = ()
    end_day: str = ""


def _check(db: Session, org: Organization, data: EventIn) -> dict:
    title = data.title.strip()
    if not title or len(title) > 160:
        raise Invalid("title")
    zone = zone_of(org)
    starts = from_local(data.day, data.start, zone)
    ends = from_local(data.end_day or data.day, data.end, zone)
    if ends <= starts or ends - starts > LONGEST:
        raise Invalid("when")
    if len(data.description) > 2000:
        raise Invalid("description")
    if len(data.location) > 200:
        raise Invalid("location")
    if data.remind_minutes not in REMINDERS:
        raise Invalid("remind")
    meeting, url = data.meeting, data.meeting_url.strip()
    if meeting not in ("none", "nezal", "link"):
        raise Invalid("meeting")
    if meeting == "nezal" and not meet_enabled():
        raise Invalid("meeting")
    if meeting == "link":
        parsed = urlparse(url)
        if parsed.scheme != "https" or not parsed.netloc or len(url) > 500 or any(c.isspace() for c in url):
            raise Invalid("meeting_url")
    else:
        url = ""
    allowed = {u.id for u in colleagues(db, org.id)}
    if any(g not in allowed for g in data.guests):
        raise Invalid("guests")
    return {"title": title, "starts_at": starts, "ends_at": ends, "description": data.description.strip() or None,
            "location": data.location.strip() or None, "meeting": meeting, "meeting_url": url or None,
            "remind_minutes": data.remind_minutes}


def create(db: Session, org: Organization, organizer: User, data: EventIn) -> CalendarEvent:
    values = _check(db, org, data)
    e = CalendarEvent(organization_id=org.id, organizer_id=organizer.id, room=_room(), **values)
    e.guests = [EventGuest(user_id=organizer.id, response="yes", responded_at=utcnow())]
    for user_id in dict.fromkeys(data.guests):
        if user_id != organizer.id:
            e.guests.append(EventGuest(user_id=user_id))
    db.add(e)
    db.flush()
    for g in e.guests:
        if g.user_id != organizer.id:
            _tell(db.get(User, g.user_id), "event_invite", e, organizer)
    return e


def update(db: Session, e: CalendarEvent, by: User, data: EventIn) -> None:
    values = _check(db, e.organization, data)
    moved = values["starts_at"] != e.starts_at or values["ends_at"] != e.ends_at
    for key, value in values.items():
        setattr(e, key, value)
    wanted = set(dict.fromkeys(data.guests)) | {e.organizer_id or by.id}
    for g in list(e.guests):
        if g.user_id not in wanted:
            _tell(g.user, "event_cancelled", e, by)
            e.guests.remove(g)
    present = {g.user_id for g in e.guests}
    for user_id in wanted - present:
        e.guests.append(EventGuest(user_id=user_id))
    db.flush()
    for g in e.guests:
        if g.user_id in wanted - present:
            _tell(db.get(User, g.user_id), "event_invite", e, by)
        elif g.user_id != by.id:
            if moved:
                g.reminded_at = g.seen_at = None
                if g.response != "pending":
                    g.response, g.responded_at = "pending", None  # a new time needs a new answer
            _tell(g.user, "event_changed", e, by)


def cancel(db: Session, e: CalendarEvent, by: User) -> None:
    if e.cancelled_at is not None:
        return
    e.cancelled_at = utcnow()
    for g in e.guests:
        if g.user_id != by.id:
            _tell(g.user, "event_cancelled", e, by)


def respond(e: CalendarEvent, g: EventGuest, response: str) -> None:
    if response not in ("yes", "maybe", "no"):
        raise Invalid("response")
    g.response, g.responded_at = response, utcnow()


def _room() -> str:
    return "nezal-" + secrets.token_urlsafe(18).replace("_", "x").replace("-", "y").lower()


# ---------- joining ----------

def join_url(e: CalendarEvent) -> str | None:
    if e.meeting == "link":
        return e.meeting_url
    if e.meeting == "nezal":
        return f"{get_settings().public_url}/meet/{e.id}"
    return None


def meeting_name(e: CalendarEvent) -> str | None:
    if e.meeting == "nezal":
        return "Nezal meeting"
    if e.meeting == "link" and e.meeting_url:
        host = (urlparse(e.meeting_url).hostname or "").lower()
        for known, name in KNOWN_MEETING_HOSTS.items():
            if host == known or host.endswith("." + known):
                return name
        return host
    return None


def can_join(e: CalendarEvent, now: datetime | None = None) -> bool:
    """A Nezal room opens 15 minutes before the start and closes an hour after the end."""
    now = now or utcnow()
    return e.cancelled_at is None and e.starts_at - timedelta(minutes=15) <= now <= e.ends_at + timedelta(hours=1)


def meeting_token(e: CalendarEvent, user: User) -> str:
    """Lets this guest into this event's room only, until an hour after it ends (Jitsi JWT sign-in)."""
    s = get_settings()
    now = utcnow()
    claims = {
        "aud": s.meet_app_id, "iss": s.meet_app_id, "sub": s.meet_xmpp_domain, "room": e.room,
        "nbf": int((now - timedelta(minutes=1)).timestamp()), "exp": int((e.ends_at + timedelta(hours=1)).timestamp()),
        "moderator": user.id == e.organizer_id,
        "context": {"user": {"id": str(user.id), "name": user.full_name, "email": user.email,
                             "moderator": user.id == e.organizer_id}},
    }
    return jwt.encode(claims, s.meet_app_secret, algorithm="HS256")


# ---------- reminders ----------

def due(db: Session, user_id: uuid.UUID, org_id: uuid.UUID, now: datetime | None = None) -> list[tuple[CalendarEvent, EventGuest]]:
    """Reminders that should show now: from `remind_minutes` before the start until the end."""
    now = now or utcnow()
    rows = mine(db, user_id, org_id, now, now + timedelta(days=1, minutes=1))
    return [(e, g) for e, g in rows
            if e.remind_minutes and g.response != "no" and e.starts_at - timedelta(minutes=e.remind_minutes) <= now < e.ends_at]


def upcoming(db: Session, user_id: uuid.UUID, org_id: uuid.UUID, now: datetime | None = None, days: int = 7,
             limit: int = 5) -> list[tuple[CalendarEvent, EventGuest]]:
    now = now or utcnow()
    return [(e, g) for e, g in mine(db, user_id, org_id, now, now + timedelta(days=days)) if g.response != "no"][:limit]


def send_reminders(db: Session, now: datetime | None = None) -> int:
    """Reminder emails, once per guest (run every minute by the calendar worker)."""
    now = now or utcnow()
    rows = db.execute(
        select(CalendarEvent, EventGuest).join(EventGuest, EventGuest.event_id == CalendarEvent.id)
        .where(CalendarEvent.cancelled_at.is_(None), CalendarEvent.remind_minutes > 0,
               CalendarEvent.ends_at > now, CalendarEvent.starts_at <= now + timedelta(minutes=max(REMINDERS)),
               EventGuest.reminded_at.is_(None), EventGuest.response != "no")
    ).all()
    sent = 0
    for e, g in rows:
        if e.starts_at - timedelta(minutes=e.remind_minutes) > now:
            continue
        g.reminded_at = now
        if e.starts_at > now:  # not for an event already under way
            _tell(g.user, "event_reminder", e, None)
            push.send(db, g.user_id, e.title, show_when(e) + (f" · {meeting_name(e)}" if meeting_name(e) else ""),
                      join_url(e) or e.link or f"{get_settings().public_url}/calendar/events/{e.id}")
            sent += 1
    db.commit()
    return sent


def as_json(e: CalendarEvent, g: EventGuest, now: datetime | None = None) -> dict:
    """For the applications' bell, pop-up and calendar button."""
    now = now or utcnow()
    return {"id": str(e.id), "title": e.title, "starts_at": e.starts_at.isoformat(), "ends_at": e.ends_at.isoformat(),
            "when": show_when(e), "location": e.location, "meeting": meeting_name(e), "join_url": join_url(e),
            "url": e.link or f"{get_settings().public_url}/calendar/events/{e.id}", "response": g.response,
            "source": e.source, "all_day": e.all_day,
            "seen": g.seen_at is not None, "started": e.starts_at <= now,
            "minutes_to_start": max(0, int((e.starts_at - now).total_seconds() // 60))}


# ---------- emails ----------

def _tell(user: User | None, key: str, e: CalendarEvent, by: User | None) -> None:
    if user is None or not user.is_active:
        return
    t = i18n.translator(user.locale or "en")
    join = join_url(e)
    lines = [show_when(e)]
    if e.location:
        lines.append(e.location)
    if join:
        lines.append(t("email.event.join", url=join))
    mailer.send(
        user.email,
        t(f"email.{key}.subject", title=e.title, when=show_when(e)),
        t(f"email.{key}.body", name=user.full_name, title=e.title, by=by.full_name if by else "Nezal",
          details="\n".join(lines), minutes=e.remind_minutes,
          link=f"{get_settings().public_url}/calendar/events/{e.id}"),
    )


# ---------- events put by the applications ----------

SOURCES = ("hr", "desk", "pos")


def put_item(db: Session, org_id: uuid.UUID, user_id: uuid.UUID, source: str, key: str, title: str,
             starts_at: datetime, ends_at: datetime, all_day: bool = False, link: str | None = None,
             remind_minutes: int = 0) -> CalendarEvent | None:
    """Add or update an application's event for one person (approved leave, a ticket's deadline)."""
    if source not in SOURCES or not key or ends_at <= starts_at:
        raise Invalid("item")
    member = db.scalar(select(Membership).where(Membership.organization_id == org_id, Membership.user_id == user_id))
    if member is None:
        return None  # not (or no longer) in this company: nothing to show
    e = db.scalar(select(CalendarEvent).where(CalendarEvent.organization_id == org_id, CalendarEvent.source == source,
                                              CalendarEvent.source_key == key))
    if e is None:
        e = CalendarEvent(organization_id=org_id, room=_room(), meeting="none", source=source, source_key=key[:120])
        db.add(e)
    moved = e.starts_at != starts_at
    e.title, e.starts_at, e.ends_at, e.all_day = title.strip()[:160] or "—", starts_at, ends_at, all_day
    e.link, e.remind_minutes, e.cancelled_at = (link or None) and link[:500], remind_minutes if remind_minutes in REMINDERS else 0, None
    e.guests = [g for g in e.guests if g.user_id == user_id] or [EventGuest(user_id=user_id, response="yes")]
    if moved:
        for g in e.guests:
            g.reminded_at = g.seen_at = None
    db.flush()
    return e


def drop_item(db: Session, org_id: uuid.UUID, source: str, key: str) -> bool:
    e = db.scalar(select(CalendarEvent).where(CalendarEvent.organization_id == org_id, CalendarEvent.source == source,
                                              CalendarEvent.source_key == key))
    if e is None:
        return False
    db.delete(e)
    return True
