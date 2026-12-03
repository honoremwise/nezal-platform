"""Nezal Campus API."""

import os
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from . import auth, events, monitoring, notify  # noqa: F401 (notify sends emails after each save; events tells Finance about fees)
from .config import get_settings
from .routes import (academic, admissions, api, attendance, apply, calendar, fees, marks, offices, portal, registration, reports, signin,
                     structure, students, theme, timetable)

get_settings()  # refuse to start without a proper secret key
monitoring.start("campus-api", "CAMPUS_")

# The API description is for development: in production it would map every endpoint for an attacker.
_DOCS = os.environ.get("CAMPUS_ENVIRONMENT", "local") != "production"
app = FastAPI(title="Nezal Campus", docs_url="/api/docs" if _DOCS else None,
              openapi_url="/api/openapi.json" if _DOCS else None, redoc_url=None)

UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}
# No signed-in person, so no cookie to protect: the public admissions pages (later).
OPEN_PATHS = ("/api/public/",)


@app.middleware("http")
async def csrf(request: Request, call_next):
    """Changes need the X-CSRF-Token header to match the campus_csrf cookie (Angular sends it)."""
    path = request.url.path
    if request.method in UNSAFE and path.startswith("/api/") and not path.startswith(OPEN_PATHS):
        cookie = request.cookies.get(auth.CSRF_COOKIE, "")
        header = request.headers.get(auth.CSRF_HEADER, "")
        if not cookie or cookie != header:
            return JSONResponse({"detail": {"code": "csrf"}}, status_code=403)
    return await call_next(request)


app.include_router(signin.router)
app.include_router(theme.router)
app.include_router(api.router)
app.include_router(calendar.router)
app.include_router(offices.router)
app.include_router(attendance.router)
app.include_router(timetable.router)
app.include_router(structure.router)
app.include_router(students.router)
app.include_router(admissions.router)
app.include_router(apply.router)
app.include_router(fees.router)
app.include_router(registration.router)
app.include_router(marks.router)
app.include_router(marks.public)
app.include_router(portal.router)
app.include_router(reports.router)
app.include_router(academic.router)
