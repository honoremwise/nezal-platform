"""The person's Nezal calendar, kept by the Nezal account service: what the bell, the reminder pop-up and the
calendar button show. Asked server to server with the platform's internal key; without it, nothing shows."""

import uuid

import httpx

from .config import get_settings

NOTHING = {"available": False, "due": [], "upcoming": [], "calendar_url": None, "new_url": None}


def fetch(user_id: uuid.UUID, org_id: uuid.UUID) -> dict:
    s = get_settings()
    if len(s.internal_key) < 32:
        return NOTHING
    try:
        r = httpx.get(f"{s.identity_internal_url}/internal/calendar", params={"user": str(user_id), "org": str(org_id)},
                      headers={"X-Nezal-Key": s.internal_key}, timeout=4)
        r.raise_for_status()
        return {**NOTHING, **r.json(), "available": True}
    except (httpx.HTTPError, ValueError):
        return NOTHING


def seen(user_id: uuid.UUID, event_id: uuid.UUID) -> None:
    s = get_settings()
    if len(s.internal_key) < 32:
        return
    try:
        httpx.post(f"{s.identity_internal_url}/internal/calendar/seen", params={"user": str(user_id), "event": str(event_id)},
                   headers={"X-Nezal-Key": s.internal_key}, timeout=4)
    except httpx.HTTPError:
        pass
