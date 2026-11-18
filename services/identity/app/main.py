"""Nezal identity service: one sign-in for every Nezal product."""

from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from .config import get_settings
from .routes import pages
from .web import csrf_middleware


def create_app() -> FastAPI:
    if len(get_settings().secret_key) < 32:
        # Signed cookies and hashed codes are only as strong as this key.
        raise RuntimeError("IDENTITY_SECRET_KEY must be set to at least 32 random characters.")
    app = FastAPI(title="Nezal identity", docs_url=None, redoc_url=None, openapi_url=None)
    app.middleware("http")(csrf_middleware)
    app.mount("/static", StaticFiles(directory=str(Path(__file__).parent / "static")), name="static")
    app.include_router(pages.router)
    return app


app = create_app()
