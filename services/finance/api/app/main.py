"""Nezal Finance API: bookkeeping, invoices and bills, banking and reports."""

import os

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from . import auth, monitoring
from .config import get_settings
from .routes import api, approvals, assets, banking, currencies, group, documents, journals, lists, orders, reports, signin, theme, trends

get_settings()  # refuse to start without a proper secret key
monitoring.start("finance-api", "FINANCE_")

# The API description is for development: in production it would map every endpoint for an attacker.
_DOCS = os.environ.get("FINANCE_ENVIRONMENT", "local") != "production"
app = FastAPI(title="Nezal Finance", docs_url="/api/docs" if _DOCS else None,
              openapi_url="/api/openapi.json" if _DOCS else None, redoc_url=None)

UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}


@app.middleware("http")
async def csrf(request: Request, call_next):
    """Changes need the X-CSRF-Token header to match the finance_csrf cookie (Angular sends it)."""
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
app.include_router(lists.router)
app.include_router(journals.router)
app.include_router(banking.router)
app.include_router(reports.router)
app.include_router(trends.router)
app.include_router(group.router)
app.include_router(orders.router)
app.include_router(approvals.router)
app.include_router(assets.router)
app.include_router(currencies.router)
# Last: its paths start with /api/{invoices|bills}, which would hide the routes above.
app.include_router(documents.router)
