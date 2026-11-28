"""/api/calendar: the person's coming events and reminders due now (from the shared Nezal calendar)."""

import uuid

from fastapi import APIRouter, Depends

from .. import calendar_link
from ..auth import Person, current_person

router = APIRouter(prefix="/api/calendar")


@router.get("")
def my_calendar(person: Person = Depends(current_person)):
    return calendar_link.fetch(person.user_id, person.org_id)


@router.post("/{event_id}/seen")
def reminder_seen(event_id: uuid.UUID, person: Person = Depends(current_person)):
    calendar_link.seen(person.user_id, event_id)
    return {"ok": True}
