"""Nezal identity service: one sign-in for every Nezal product."""

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import catalog, monitoring
from .config import get_settings
from .db import SessionLocal
from .routes import admin, calendar, oidc, pages, public, security, status, students, team, theme
from .web import csrf_middleware


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Keep the list of applications and product clients in the database up to date.
    with SessionLocal() as db:
        catalog.ensure_catalog(db)
    yield


def create_app() -> FastAPI:
    if len(get_settings().secret_key) < 32:
        # Signed cookies and hashed codes are only as strong as this key.
        raise RuntimeError("IDENTITY_SECRET_KEY must be set to at least 32 random characters.")
    monitoring.start("identity", "IDENTITY_")
    app = FastAPI(title="Nezal identity", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    app.middleware("http")(csrf_middleware)
    app.mount("/static", StaticFiles(directory=str(Path(__file__).parent / "static")), name="static")
    app.include_router(pages.router)
    app.include_router(status.router)
    app.include_router(oidc.router)
    app.include_router(public.router)
    app.include_router(admin.router)
    app.include_router(team.router)
    app.include_router(calendar.router)
    app.include_router(students.router)
    app.include_router(security.router)
    app.include_router(theme.router)

    @app.exception_handler(StarletteHTTPException)
    async def friendly_errors(request: Request, exc: StarletteHTTPException):
        # People get a Nezal page; programs (products calling /token, /userinfo) keep JSON.
        if exc.status_code == 404 and "text/html" in request.headers.get("accept", ""):
            from .web import render

            if not hasattr(request.state, "csrf"):
                request.state.csrf = ""
            return render(request, "access.html", 404, problem="access.not_found")
        return await http_exception_handler(request, exc)

    return app


app = create_app()
