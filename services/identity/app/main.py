"""Nezal identity service: one sign-in for every Nezal product."""

from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from .routes import pages
from .web import csrf_middleware


def create_app() -> FastAPI:
    app = FastAPI(title="Nezal identity", docs_url=None, redoc_url=None, openapi_url=None)
    app.middleware("http")(csrf_middleware)
    app.mount("/static", StaticFiles(directory=str(Path(__file__).parent / "static")), name="static")
    app.include_router(pages.router)
    return app


app = create_app()
