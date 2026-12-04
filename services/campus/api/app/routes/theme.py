"""Light or dark, the same in every Nezal application: kept on the person's Nezal account, asked server to server
with the platform's internal key (the same file in every application)."""

import httpx
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from ..auth import Person, current_person
from ..config import get_settings

router = APIRouter(prefix="/api")


def _call(method: str, person: Person, body: dict | None = None) -> str | None:
    s = get_settings()
    if len(s.internal_key) < 32:
        return None
    try:
        r = httpx.request(method, f"{s.identity_internal_url}/internal/theme", params={"user": str(person.user_id)},
                          json=body, headers={"X-Nezal-Key": s.internal_key}, timeout=4)
        r.raise_for_status()
        return r.json().get("theme")
    except (httpx.HTTPError, ValueError):
        return None


@router.get("/theme")
def my_theme(person: Person = Depends(current_person)):
    return {"theme": _call("GET", person)}  # None: the account service is not reachable; the device's choice stays


class ThemeIn(BaseModel):
    theme: str = Field(pattern="^(light|dark)$")


@router.put("/theme")
def set_my_theme(data: ThemeIn, person: Person = Depends(current_person)):
    return {"theme": _call("PUT", person, {"theme": data.theme}) or data.theme}
