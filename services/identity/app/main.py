"""Nezal identity service: one sign-in for every Nezal product."""

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from . import catalog
from .config import get_settings
from .db import SessionLocal
from .routes import admin, oidc, pages, public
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
    app = FastAPI(title="Nezal identity", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    app.middleware("http")(csrf_middleware)
    app.mount("/static", StaticFiles(directory=str(Path(__file__).parent / "static")), name="static")
    app.include_router(pages.router)
    app.include_router(oidc.router)
    app.include_router(public.router)
    app.include_router(admin.router)
    return app


app = create_app()
