"""Nezal POS API."""

import os
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from . import auth, events, monitoring  # noqa: F401 (events: shared data sent to the other applications)
from .config import get_settings
from .routes import (attention, calendar, api, business, catalog, coupons, customers, dashboard, deliveries, held, insurance, purchases,
                     reports, restaurant, returns, sales, signin, stock, theme)

get_settings()  # refuse to start without a proper secret key
monitoring.start("pos-api", "POS_")

# The API description is for development: in production it would map every endpoint for an attacker.
_DOCS = os.environ.get("POS_ENVIRONMENT", "local") != "production"
app = FastAPI(title="Nezal POS", docs_url="/api/docs" if _DOCS else None,
              openapi_url="/api/openapi.json" if _DOCS else None, redoc_url=None)

UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}


@app.middleware("http")
async def csrf(request: Request, call_next):
    """Changes need the X-CSRF-Token header to match the pos_csrf cookie (Angular sends it)."""
    if request.method in UNSAFE and request.url.path.startswith("/api/"):
        cookie = request.cookies.get(auth.CSRF_COOKIE, "")
        header = request.headers.get(auth.CSRF_HEADER, "")
        if not cookie or cookie != header:
            return JSONResponse({"detail": {"code": "csrf"}}, status_code=403)
    return await call_next(request)


app.include_router(signin.router)
app.include_router(theme.router)
app.include_router(api.router)
app.include_router(calendar.router)
app.include_router(attention.router)
app.include_router(stock.router)
app.include_router(purchases.router)
app.include_router(sales.router)
app.include_router(coupons.router)
app.include_router(reports.router)
app.include_router(deliveries.router)
app.include_router(returns.router)
app.include_router(business.router)
app.include_router(customers.router)
app.include_router(catalog.router)
app.include_router(held.router)
app.include_router(dashboard.router)
app.include_router(insurance.router)
app.include_router(restaurant.router)
