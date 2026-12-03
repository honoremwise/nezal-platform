"""Nezal HR API."""

import os
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from . import auth, events, monitoring  # noqa: F401 (events: shared data sent to the other applications)
from .config import get_settings
from . import audit, notify  # noqa: F401  (change history on each save; queued emails after it)
from .routes import api, attendance, benefits, calendar, certificates, compensation, consultants, dashboard, employees, feedback, gate, governance, growth, hiring, learning, leave, notifications, office, pay_documents, payroll, payroll_files, people, photos, positions, privacy, reports, sessions, signin, signing, surveys, theme, timesheets

get_settings()  # refuse to start without a proper secret key
monitoring.start("hr-api", "HR_")

# The API description is for development: in production it would map every endpoint for an attacker.
_DOCS = os.environ.get("HR_ENVIRONMENT", "local") != "production"
app = FastAPI(title="Nezal HR", docs_url="/api/docs" if _DOCS else None,
              openapi_url="/api/openapi.json" if _DOCS else None, redoc_url=None)

UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}


@app.middleware("http")
async def csrf(request: Request, call_next):
    """Changes need the X-CSRF-Token header to match the hr_csrf cookie (Angular sends it)."""
    # The public careers page (no sign-in, no cookies to protect) is the one exception.
    if request.method in UNSAFE and request.url.path.startswith("/api/") and not request.url.path.startswith("/api/public/"):
        cookie = request.cookies.get(auth.CSRF_COOKIE, "")
        header = request.headers.get(auth.CSRF_HEADER, "")
        if not cookie or cookie != header:
            return JSONResponse({"detail": {"code": "csrf"}}, status_code=403)
    return await call_next(request)


app.include_router(signin.router)
app.include_router(theme.router)
app.include_router(payroll_files.router)
app.include_router(api.router)
app.include_router(calendar.router)
app.include_router(gate.router)
app.include_router(employees.router)
app.include_router(leave.router)
app.include_router(attendance.router)
app.include_router(dashboard.router)
app.include_router(people.router)
app.include_router(hiring.router)
app.include_router(growth.router)
app.include_router(learning.router)
app.include_router(signing.router)
app.include_router(compensation.router)
app.include_router(feedback.router)
app.include_router(certificates.router)
app.include_router(benefits.router)
app.include_router(governance.router)
app.include_router(pay_documents.router)
app.include_router(office.router)
app.include_router(payroll.router)
app.include_router(consultants.router)
app.include_router(timesheets.router)
app.include_router(positions.router)
app.include_router(privacy.router)
app.include_router(reports.router)
app.include_router(photos.router)
app.include_router(sessions.router)
app.include_router(notifications.router)
app.include_router(surveys.router)
