"""Reports, for administrators (every desk) and desk leads (their desks): what came in, what was solved,
deadlines met, how fast, and how satisfied requesters were."""

import csv
import io
import statistics
import uuid
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import Person, current_person
from ..models import OPEN_STATUSES, Ticket, utcnow
from .api import my_desks, problem, tenant_db

router = APIRouter(prefix="/api")
TIMEZONE = ZoneInfo("Africa/Kigali")

def _minutes(a: datetime | None, b: datetime | None) -> float | None:
    return (b - a).total_seconds() / 60 if a and b else None

def _median(values: list[float]) -> int | None:
    return int(statistics.median(values)) if values else None

def _pct(part: int, whole: int) -> int | None:
    return round(100 * part / whole) if whole else None

def summary(tickets: list[Ticket]) -> dict:
    responded = [t for t in tickets if t.first_response_at]
    resolved = [t for t in tickets if t.resolved_at]
    rated = [t.rating for t in tickets if t.rating]
    return {
        "created": len(tickets), "resolved": len(resolved),
        "open": sum(1 for t in tickets if t.status in OPEN_STATUSES),
        "declined": sum(1 for t in tickets if t.status == "declined"),
        "respond_met": _pct(sum(1 for t in responded if not t.respond_breached), len(responded)),
        "resolve_met": _pct(sum(1 for t in resolved if not t.resolve_breached), len(resolved)),
        "median_first_response": _median([_minutes(t.created_at, t.first_response_at) for t in responded]),
        "median_resolution": _median([_minutes(t.created_at, t.resolved_at) for t in resolved]),
        "satisfaction": round(sum(rated) / len(rated), 1) if rated else None, "ratings": len(rated),
    }

def _group(tickets: list[Ticket], key) -> list[dict]:
    groups: dict[str, list[Ticket]] = {}
    for t in tickets:
        groups.setdefault(key(t) or "–", []).append(t)
    return sorted(({"name": k, **summary(v)} for k, v in groups.items()), key=lambda r: -r["created"])

@router.get("/reports")
def report(start: date | None = Query(None, alias="from"), end: date | None = Query(None, alias="to"),
           desk_id: uuid.UUID | None = None, format: str = "json",
           person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    desks = {d for d, role in my_desks(db, person).items() if role in ("lead", "admin")}
    if not desks:
        raise problem(403, "leads_only")
    if desk_id:
        if desk_id not in desks:
            raise problem(403, "leads_only")
        desks = {desk_id}
    end = end or utcnow().astimezone(TIMEZONE).date()
    start = start or end - timedelta(days=29)
    if end < start or (end - start).days > 366:
        raise problem(422, "invalid", "from")
    since = datetime.combine(start, time.min, TIMEZONE)
    until = datetime.combine(end + timedelta(days=1), time.min, TIMEZONE)
    tickets = list(db.scalars(select(Ticket).where(Ticket.org_id == person.org_id, Ticket.desk_id.in_(list(desks)),
                                                   Ticket.created_at >= since, Ticket.created_at < until)))
    now = utcnow()
    backlog = list(db.scalars(select(Ticket).where(Ticket.org_id == person.org_id, Ticket.desk_id.in_(list(desks)),
                                                   Ticket.status.in_(OPEN_STATUSES))))
    late = [t for t in backlog if t.status in ("new", "open") and
            (t.resolve_by < now or (t.first_response_at is None and t.respond_by < now))]
    days = []
    for i in range((end - start).days + 1):
        d = start + timedelta(days=i)
        days.append({"day": d.isoformat(),
                     "created": sum(1 for t in tickets if t.created_at.astimezone(TIMEZONE).date() == d),
                     "resolved": sum(1 for t in tickets if t.resolved_at and t.resolved_at.astimezone(TIMEZONE).date() == d)})
    data = {"from": start.isoformat(), "to": end.isoformat(), "totals": summary(tickets),
            "backlog": {"open": len(backlog), "late": len(late), "unassigned": sum(1 for t in backlog if not t.assignee_email),
                        "waiting_approval": sum(1 for t in backlog if t.status == "approval")},
            "by_desk": _group(tickets, lambda t: t.desk.name), "by_type": _group(tickets, lambda t: t.type.name if t.type else None),
            "by_category": _group(tickets, lambda t: t.category.name if t.category else None),
            "by_priority": _group(tickets, lambda t: t.priority), "by_agent": _group(tickets, lambda t: t.assignee_name),
            "days": days}
    if format == "csv":
        buf = io.StringIO()
        w = csv.writer(buf)
        keys = ["created", "resolved", "open", "declined", "respond_met", "resolve_met", "median_first_response",
                "median_resolution", "satisfaction", "ratings"]
        w.writerow(["group", "name", *keys])
        for group in ("by_desk", "by_type", "by_category", "by_priority", "by_agent"):
            for r in data[group]:
                w.writerow([group[3:], r["name"], *[r[k] if r[k] is not None else "" for k in keys]])
        return Response(buf.getvalue(), media_type="text/csv",
                        headers={"Content-Disposition": f'attachment; filename="service-desk-{start}-{end}.csv"'})
    return data

