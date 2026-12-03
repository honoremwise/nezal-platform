"""Nezal Service Desk API."""

import os
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from . import auth, events, monitoring  # noqa: F401 (events: shared data sent to the other applications)
from .config import get_settings
from .routes import api, articles, calendar, desks, files, notices, payees, payments, public, reports, signin, theme, tickets

get_settings()  # refuse to start without a proper secret key
monitoring.start("desk-api", "DESK_")

# The API description is for development: in production it would map every endpoint for an attacker.
_DOCS = os.environ.get("DESK_ENVIRONMENT", "local") != "production"
app = FastAPI(title="Nezal Service Desk", docs_url="/api/docs" if _DOCS else None,
              openapi_url="/api/openapi.json" if _DOCS else None, redoc_url=None)

UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}
# No signed-in person, so no cookie to protect: the help centre's forms, ticket links and the mail provider.
OPEN_PATHS = ("/api/public/", "/api/inbound/")


@app.middleware("http")
async def csrf(request: Request, call_next):
    """Changes need the X-CSRF-Token header to match the desk_csrf cookie (Angular sends it)."""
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
app.include_router(desks.router)
app.include_router(tickets.router)
app.include_router(articles.router)
app.include_router(reports.router)
app.include_router(public.router)
app.include_router(files.router)
app.include_router(notices.router)
app.include_router(payees.router)
app.include_router(payments.router)
