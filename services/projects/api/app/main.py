"""Nezal Projects API."""

import os

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from . import auth, monitoring
from .config import get_settings
from .routes import api, files, goals, notices, portfolios, projects, reports, signin, tasks, theme

get_settings()  # refuse to start without a proper secret key
monitoring.start("projects-api", "PROJECTS_")

# The API description is for development: in production it would map every endpoint for an attacker.
_DOCS = os.environ.get("PROJECTS_ENVIRONMENT", "local") != "production"
app = FastAPI(title="Nezal Projects", docs_url="/api/docs" if _DOCS else None,
              openapi_url="/api/openapi.json" if _DOCS else None, redoc_url=None)

UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}


@app.middleware("http")
async def csrf(request: Request, call_next):
    """Changes need the X-CSRF-Token header to match the projects_csrf cookie (Angular sends it)."""
    path = request.url.path
    if request.method in UNSAFE and path.startswith("/api/"):
        cookie = request.cookies.get(auth.CSRF_COOKIE, "")
        header = request.headers.get(auth.CSRF_HEADER, "")
        if not cookie or cookie != header:
            return JSONResponse({"detail": {"code": "csrf"}}, status_code=403)
    return await call_next(request)


app.include_router(signin.router)
app.include_router(theme.router)
app.include_router(api.router)
app.include_router(projects.router)
app.include_router(tasks.router)
app.include_router(portfolios.router)
app.include_router(goals.router)
app.include_router(reports.router)
app.include_router(files.router)
app.include_router(notices.router)
