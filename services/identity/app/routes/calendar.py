"""The shared calendar on the account site, the meeting room page, and the calendar the applications ask for."""

import calendar as monthly
import hmac
import uuid
from datetime import date, datetime, timedelta
from urllib.parse import quote

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import calendar as cal
from ..config import get_settings
from ..db import get_db
from ..models import CalendarEvent, Membership, Organization, User, utcnow
from ..web import check_csrf, current_session, redirect, render

router = APIRouter()


def _member(request: Request, db: Session) -> tuple[User, Membership]:
    session = current_session(request, db)
    if session is None:
        target = request.url.path + (f"?{request.url.query}" if request.url.query else "")
        raise HTTPException(status_code=303, headers={"Location": "/login?next=" + quote(target)})
    memberships = session.user.memberships
    membership = next((m for m in memberships if m.organization_id == session.organization_id), None)
    if membership is None and len(memberships) == 1:
        membership = memberships[0]
    if membership is None:
        raise HTTPException(status_code=303, headers={"Location": "/choose-organization" if memberships else "/home"})
    if membership.organization.status != "active":
        raise HTTPException(status_code=303, headers={"Location": "/home?stay=1"})
    return session.user, membership


def _event(db: Session, event_id: uuid.UUID, user: User, membership: Membership) -> CalendarEvent:
    e = db.get(CalendarEvent, event_id)
    if e is None or e.organization_id != membership.organization_id or cal.guest_of(e, user) is None:
        raise HTTPException(status_code=404)
    return e


def _month(value: str | None) -> date:
    try:
        y, m = (int(x) for x in (value or "").split("-")[:2])
        return date(y, m, 1)
    except ValueError:
        today = cal.local(utcnow()).date()
        return today.replace(day=1)


@router.get("/calendar")
def calendar_page(request: Request, m: str | None = None, db: Session = Depends(get_db)):
    user, membership = _member(request, db)
    first = _month(m)
    weeks = monthly.Calendar(firstweekday=0).monthdatescalendar(first.year, first.month)
    tz = cal.zone_of(membership.organization)
    start = datetime.combine(weeks[0][0], datetime.min.time(), tzinfo=tz)
    end = datetime.combine(weeks[-1][-1] + timedelta(days=1), datetime.min.time(), tzinfo=tz)
    by_day: dict[date, list] = {}
    for e, g in cal.mine(db, user.id, membership.organization_id, start, end):
        day, last = cal.local(e.starts_at, tz).date(), cal.local(e.ends_at - timedelta(seconds=1), tz).date()
        while day <= last:
            by_day.setdefault(day, []).append((e, g))
            day += timedelta(days=1)
    today = cal.local(utcnow(), tz).date()
    prev_m = (first - timedelta(days=1)).replace(day=1)
    next_m = (first + timedelta(days=32)).replace(day=1)
    from .. import push

    return render(request, "calendar.html", user=user, org=membership.organization, weeks=weeks, first=first,
                  push_key=get_settings().push_public_key if push.enabled() else "",
                  by_day=by_day, today=today, prev_m=prev_m, next_m=next_m, local=lambda m: cal.local(m, tz),
                  soon=cal.upcoming(db, user.id, membership.organization_id, limit=8),
                  show_when=cal.show_when, meeting_name=cal.meeting_name)


def _form_page(request: Request, db: Session, user: User, membership: Membership, values: dict,
               event: CalendarEvent | None = None, error: str | None = None, status_code: int = 200):
    people = [u for u in cal.colleagues(db, membership.organization_id) if u.id != user.id]
    return render(request, "event_form.html", status_code, user=user, org=membership.organization, people=people,
                  values=values, event=event, error=error, reminders=cal.REMINDERS, meet_enabled=cal.meet_enabled(),
                  zone=membership.organization.timezone)


def _values_of(e: CalendarEvent) -> dict:
    zone = cal.zone_of(e.organization)
    start, end = cal.local(e.starts_at, zone), cal.local(e.ends_at, zone)
    return {"title": e.title, "day": start.date().isoformat(), "start": f"{start:%H:%M}",
            "end_day": end.date().isoformat() if end.date() != start.date() else "", "end": f"{end:%H:%M}",
            "location": e.location or "",
            "description": e.description or "", "meeting": e.meeting, "meeting_url": e.meeting_url or "",
            "remind_minutes": e.remind_minutes, "guests": {str(g.user_id) for g in e.guests}}


async def _read_form(request: Request) -> tuple[cal.EventIn, dict]:
    form = await request.form()
    check_csrf(request, str(form.get("csrf", "")))
    guests = []
    for raw in form.getlist("guests"):
        try:
            guests.append(uuid.UUID(str(raw)))
        except ValueError:
            continue
    try:
        remind = int(str(form.get("remind_minutes", "10")))
    except ValueError:
        remind = -1
    data = cal.EventIn(
        title=str(form.get("title", "")), day=str(form.get("day", "")), start=str(form.get("start", "")),
        end=str(form.get("end", "")), end_day=str(form.get("end_day", "")), description=str(form.get("description", "")),
        location=str(form.get("location", "")), meeting=str(form.get("meeting", "none")),
        meeting_url=str(form.get("meeting_url", "")), remind_minutes=remind, guests=tuple(guests))
    values = {**data.__dict__, "guests": {str(g) for g in guests}}
    return data, values


@router.get("/calendar/new")
def new_event_page(request: Request, d: str | None = None, db: Session = Depends(get_db)):
    user, membership = _member(request, db)
    now = cal.local(utcnow(), cal.zone_of(membership.organization))
    try:
        day = date.fromisoformat(d) if d else now.date()
    except ValueError:
        day = now.date()
    start = (now + timedelta(hours=1)).replace(minute=0) if day == now.date() else now.replace(hour=9, minute=0)
    values = {"title": "", "day": day.isoformat(), "start": f"{start:%H:%M}", "end_day": "",
              "end": f"{start + timedelta(minutes=30):%H:%M}", "location": "", "description": "",
              "meeting": "nezal" if cal.meet_enabled() else "none", "meeting_url": "", "remind_minutes": 10,
              "guests": set()}
    return _form_page(request, db, user, membership, values)


@router.post("/calendar/events")
async def create_event(request: Request, db: Session = Depends(get_db)):
    user, membership = _member(request, db)
    data, values = await _read_form(request)
    try:
        e = cal.create(db, membership.organization, user, data)
    except cal.Invalid as exc:
        db.rollback()
        return _form_page(request, db, user, membership, values, error=str(exc), status_code=422)
    db.commit()
    return redirect(f"/calendar/events/{e.id}?notice=created")


@router.get("/calendar/events/{event_id}")
def event_page(request: Request, event_id: uuid.UUID, db: Session = Depends(get_db)):
    user, membership = _member(request, db)
    e = _event(db, event_id, user, membership)
    me = cal.guest_of(e, user)
    guests = sorted(e.guests, key=lambda g: (g.user_id != e.organizer_id, g.user.full_name.lower()))
    return render(request, "event.html", user=user, org=membership.organization, e=e, me=me, guests=guests,
                  when=cal.show_when(e), join=cal.join_url(e), meeting=cal.meeting_name(e),
                  can_join=cal.can_join(e), organizer=user.id == e.organizer_id, ended=e.ends_at <= utcnow(),
                  notice=request.query_params.get("notice"))


@router.get("/calendar/events/{event_id}/edit")
def edit_event_page(request: Request, event_id: uuid.UUID, db: Session = Depends(get_db)):
    user, membership = _member(request, db)
    e = _event(db, event_id, user, membership)
    if e.organizer_id != user.id or e.cancelled_at is not None or e.source:
        raise HTTPException(status_code=404)
    return _form_page(request, db, user, membership, _values_of(e), event=e)


@router.post("/calendar/events/{event_id}")
async def update_event(request: Request, event_id: uuid.UUID, db: Session = Depends(get_db)):
    user, membership = _member(request, db)
    e = _event(db, event_id, user, membership)
    if e.organizer_id != user.id or e.cancelled_at is not None or e.source:
        raise HTTPException(status_code=404)
    data, values = await _read_form(request)
    try:
        cal.update(db, e, user, data)
    except cal.Invalid as exc:
        db.rollback()
        return _form_page(request, db, user, membership, values, event=e, error=str(exc), status_code=422)
    db.commit()
    return redirect(f"/calendar/events/{e.id}?notice=saved")


@router.post("/calendar/events/{event_id}/cancel")
def cancel_event(request: Request, event_id: uuid.UUID, csrf: str = Form(""), db: Session = Depends(get_db)):
    check_csrf(request, csrf)
    user, membership = _member(request, db)
    e = _event(db, event_id, user, membership)
    if e.organizer_id != user.id:
        raise HTTPException(status_code=404)
    cal.cancel(db, e, user)
    db.commit()
    return redirect(f"/calendar/events/{e.id}?notice=cancelled")


@router.post("/calendar/events/{event_id}/respond")
def respond_event(request: Request, event_id: uuid.UUID, response: str = Form(""), csrf: str = Form(""),
                  db: Session = Depends(get_db)):
    check_csrf(request, csrf)
    user, membership = _member(request, db)
    e = _event(db, event_id, user, membership)
    try:
        cal.respond(e, cal.guest_of(e, user), response)
    except cal.Invalid:
        raise HTTPException(status_code=400)
    db.commit()
    return redirect(f"/calendar/events/{e.id}?notice=answered")


@router.get("/meet/{event_id}")
def meeting_page(request: Request, event_id: uuid.UUID, db: Session = Depends(get_db)):
    """The event's room on Nezal's meeting server, for its guests only."""
    user, membership = _member(request, db)
    e = _event(db, event_id, user, membership)
    if e.meeting == "link" and e.meeting_url:
        return redirect(e.meeting_url)
    if e.meeting != "nezal" or not cal.meet_enabled():
        raise HTTPException(status_code=404)
    if not cal.can_join(e):
        return redirect(f"/calendar/events/{e.id}?notice=closed")
    settings = get_settings()
    return render(request, "meet.html", user=user, e=e, meet_url=settings.meet_url.rstrip("/"),
                  meet_host=settings.meet_url.split("://", 1)[-1].rstrip("/"), token=cal.meeting_token(e, user))


# ---------- reminders on the account site ----------

@router.get("/calendar/due")
def due_here(request: Request, db: Session = Depends(get_db)):
    session = current_session(request, db)
    if session is None or session.organization_id is None:
        return JSONResponse({"due": []})
    now = utcnow()
    return {"due": [cal.as_json(e, g, now) for e, g in cal.due(db, session.user_id, session.organization_id, now)]}


@router.post("/calendar/due/{event_id}/seen")
async def seen_here(request: Request, event_id: uuid.UUID, db: Session = Depends(get_db)):
    session = current_session(request, db)
    check_csrf(request, request.headers.get("X-CSRF-Token", ""))
    if session is None:
        raise HTTPException(status_code=401)
    _mark_seen(db, session.user_id, event_id)
    return {"ok": True}


def _mark_seen(db: Session, user_id: uuid.UUID, event_id: uuid.UUID) -> None:
    e = db.get(CalendarEvent, event_id)
    g = next((x for x in (e.guests if e else []) if x.user_id == user_id), None)
    if g is not None and g.seen_at is None:
        g.seen_at = utcnow()
        db.commit()


# ---------- for the applications (server to server) ----------

def _app(request: Request) -> None:
    key = get_settings().internal_key
    given = request.headers.get("X-Nezal-Key", "")
    if len(key) < 32 or not hmac.compare_digest(key, given):  # a short key counts as none
        raise HTTPException(status_code=404)


@router.get("/internal/calendar")
def calendar_for_app(request: Request, user: uuid.UUID, org: uuid.UUID, db: Session = Depends(get_db)):
    """What the bell, the pop-up and the calendar button show in HR, POS and Service Desk."""
    _app(request)
    now = utcnow()
    return {"calendar_url": f"{get_settings().public_url}/calendar",
            "new_url": f"{get_settings().public_url}/calendar/new",
            "due": [cal.as_json(e, g, now) for e, g in cal.due(db, user, org, now)],
            "upcoming": [cal.as_json(e, g, now) for e, g in cal.upcoming(db, user, org, now)]}


@router.post("/internal/calendar/seen")
def seen_from_app(request: Request, user: uuid.UUID, event: uuid.UUID, db: Session = Depends(get_db)):
    _app(request)
    _mark_seen(db, user, event)
    return {"ok": True}


class ItemIn(BaseModel):
    org: uuid.UUID
    user: uuid.UUID | None = None
    email: str | None = Field(default=None, max_length=254)  # or the person's Nezal email
    source: str = Field(max_length=12)
    key: str = Field(min_length=1, max_length=120)
    title: str = Field(min_length=1, max_length=160)
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    first_day: date | None = None  # all-day items (leave): first and last day, in the company's time zone
    last_day: date | None = None
    link: str | None = Field(default=None, max_length=500)
    remind_minutes: int = 0


@router.post("/internal/calendar/items")
def put_app_item(data: ItemIn, request: Request, db: Session = Depends(get_db)):
    """An application's event for one person, added or updated (approved leave, a ticket's deadline)."""
    _app(request)
    org = db.get(Organization, data.org)
    if org is None:
        raise HTTPException(status_code=404)
    all_day = data.first_day is not None
    if all_day:
        zone = cal.zone_of(org)
        last = data.last_day or data.first_day
        starts = datetime.combine(data.first_day, datetime.min.time(), tzinfo=zone)
        ends = datetime.combine(last + timedelta(days=1), datetime.min.time(), tzinfo=zone)
    else:
        starts, ends = data.starts_at, data.ends_at
        if starts is None or ends is None or starts.tzinfo is None:
            raise HTTPException(status_code=422)
    user_id = data.user
    if user_id is None and data.email:
        user_id = db.scalar(select(User.id).where(func.lower(User.email) == data.email.strip().lower()))
    if user_id is None:
        return {"ok": True, "id": None}  # no Nezal account for this person: nothing to show
    try:
        e = cal.put_item(db, org.id, user_id, data.source, data.key, data.title, starts, ends, all_day=all_day,
                         link=data.link, remind_minutes=data.remind_minutes)
    except cal.Invalid:
        raise HTTPException(status_code=422)
    db.commit()
    return {"ok": True, "id": str(e.id) if e else None}


@router.delete("/internal/calendar/items")
def drop_app_item(request: Request, org: uuid.UUID, source: str, key: str, db: Session = Depends(get_db)):
    _app(request)
    gone = cal.drop_item(db, org, source, key)
    db.commit()
    return {"ok": True, "removed": gone}


# ---------- certificates (the gateway asks before getting one) ----------

APP_PREFIXES = ("pos", "hr", "servicedesk", "campus", "tasks", "projects", "finance")


@router.get("/internal/tls-allowed")
def tls_allowed(domain: str, db: Session = Depends(get_db)):
    """Caddy asks before getting a certificate for a name (on-demand TLS): only Nezal's own names and the address of an
    existing company, so nobody can make the gateway fetch certificates for made-up names. Reached only inside the
    platform (the public gateway answers 404 for /internal/)."""
    base = get_settings().base_domain.lower()
    name = domain.strip().lower().rstrip(".")
    if name == f"account.{base}":
        return {"ok": True}
    parts = name.removesuffix(f".{base}").split(".") if name.endswith(f".{base}") else []
    if len(parts) == 2 and parts[0] in APP_PREFIXES:
        if db.scalar(select(Organization.id).where(Organization.slug == parts[1])) is not None:
            return {"ok": True}
    raise HTTPException(status_code=404)


# ---------- reminders on this device even when Nezal is closed (Web Push) ----------

SERVICE_WORKER = """// Nezal calendar reminders, shown even when no Nezal page is open; and the list of the person's applications
// kept for opening without internet (the installed Nezal app opens on it). Signing out wipes it.
const CACHE = 'nezal-account-v1';
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', (event) => event.waitUntil(self.clients.claim()));
self.addEventListener('fetch', (event) => {
  const url = new URL(event.request.url);
  if (url.origin !== self.location.origin) return;
  if (url.pathname === '/logout' || url.pathname === '/signout') {
    event.waitUntil(caches.delete(CACHE));
    return;
  }
  if (event.request.mode !== 'navigate' || url.pathname !== '/home') return;
  event.respondWith(fetch(event.request).then((r) => {
    if (r.ok && !r.redirected && url.searchParams.get('stay')) {
      const copy = r.clone();
      caches.open(CACHE).then((c) => c.put('/home', copy));
    }
    return r;
  }).catch(() => caches.match('/home').then((kept) => kept || Response.error())));
});
self.addEventListener('push', (event) => {
  let data = {};
  try { data = event.data ? event.data.json() : {}; } catch (e) { data = { title: 'Nezal', body: event.data && event.data.text() }; }
  event.waitUntil(self.registration.showNotification(data.title || 'Nezal', {
    body: data.body || '', tag: data.url || 'nezal', data: { url: data.url || '/calendar' } }));
});
self.addEventListener('notificationclick', (event) => {
  event.notification.close();
  event.waitUntil(self.clients.openWindow(event.notification.data.url));
});
"""


@router.get("/sw.js")
def service_worker():
    from fastapi import Response

    return Response(SERVICE_WORKER, media_type="text/javascript", headers={"Cache-Control": "no-cache"})


class DeviceIn(BaseModel):
    endpoint: str = Field(max_length=1000)
    keys: dict[str, str]


@router.post("/calendar/push")
def turn_on_push(data: DeviceIn, request: Request, db: Session = Depends(get_db)):
    from .. import push
    from ..models import PushDevice

    session = current_session(request, db)
    check_csrf(request, request.headers.get("X-CSRF-Token", ""))
    if session is None:
        raise HTTPException(status_code=401)
    if not push.enabled() or not data.endpoint.startswith("https://") or not data.keys.get("p256dh") or not data.keys.get("auth"):
        raise HTTPException(status_code=422)
    d = db.scalar(select(PushDevice).where(PushDevice.endpoint == data.endpoint))
    if d is None:
        d = PushDevice(endpoint=data.endpoint)
        db.add(d)
    d.user_id, d.p256dh, d.auth = session.user_id, data.keys["p256dh"][:200], data.keys["auth"][:100]
    db.commit()
    return {"ok": True}


@router.get("/manifest.webmanifest")
def web_manifest():
    """Nezal (the account site) on the home screen: opens on the person's applications; needed on iPhone for reminders."""
    from fastapi.responses import JSONResponse as Json

    return Json({"name": "Nezal", "short_name": "Nezal", "start_url": "/start", "scope": "/", "display": "standalone",
                 "background_color": "#F5F6F8", "theme_color": "#13203B",
                 "icons": [{"src": "/static/icons/icon-192.png", "sizes": "192x192", "type": "image/png"},
                           {"src": "/static/icons/icon-512.png", "sizes": "512x512", "type": "image/png"},
                           {"src": "/static/icons/maskable-512.png", "sizes": "512x512", "type": "image/png",
                            "purpose": "maskable"}]}, media_type="application/manifest+json")
