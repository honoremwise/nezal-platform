"""The platform's status, for everyone: each application answering or not, and how fast. /status.json is for an uptime
monitor (it answers 503 when something is down, so the monitor alerts). Checked at most every 30 seconds."""

import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_db
from ..web import render

router = APIRouter()
_cache: dict = {"at": 0.0, "rows": []}


def _check(name: str, url: str) -> dict:
    started = time.monotonic()
    try:
        with urllib.request.urlopen(url, timeout=3) as r:  # noqa: S310 (addresses inside the platform, from settings)
            ok = 200 <= r.status < 300
    except Exception:
        ok = False
    return {"name": name, "up": ok, "ms": round((time.monotonic() - started) * 1000)}


def status_rows(db: Session) -> list[dict]:
    now = time.monotonic()
    if now - _cache["at"] < 30 and _cache["rows"]:
        return _cache["rows"]
    started = time.monotonic()
    try:
        db.execute(text("SELECT 1"))
        account = {"name": "Nezal account", "up": True, "ms": round((time.monotonic() - started) * 1000)}
    except Exception:
        account = {"name": "Nezal account", "up": False, "ms": 0}
    targets = [x.split("=", 1) for x in get_settings().status_targets.split(",") if "=" in x]
    with ThreadPoolExecutor(max_workers=8) as pool:
        rows = [account, *pool.map(lambda t: _check(t[0].strip(), t[1].strip()), targets)]
    _cache.update(at=now, rows=rows)
    return rows


@router.get("/status.json")
def status_json(db: Session = Depends(get_db)):
    rows = status_rows(db)
    up = all(r["up"] for r in rows)
    return JSONResponse({"status": "ok" if up else "degraded", "services": rows}, status_code=200 if up else 503)


@router.get("/status")
def status_page(request: Request, db: Session = Depends(get_db)):
    rows = status_rows(db)
    return render(request, "status.html", rows=rows, up=all(r["up"] for r in rows))
