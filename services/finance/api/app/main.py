"""Nezal Finance API: bookkeeping, invoices and bills, banking and reports."""


from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from . import auth, monitoring
from .config import get_settings
from .routes import (account_data, api, approvals, assets, banking, currencies, documents, feeds, group, hooks, imports, journals, lists,
                     orders, production, reports, service, signin, theme, trends, warehouse)

get_settings()  # refuse to start without a proper secret key
monitoring.start("finance-api", "FINANCE_")

# The API description is for development: in production it would map every endpoint for an attacker.
_DOCS = True  # the API is documented for programs that use it with an API key (/api/docs)
app = FastAPI(title="Nezal Finance", docs_url="/api/docs" if _DOCS else None,
              openapi_url="/api/openapi.json" if _DOCS else None, redoc_url=None)

UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}


@app.middleware("http")
async def csrf(request: Request, call_next):
    """Changes need the X-CSRF-Token header to match the finance_csrf cookie (Angular sends it)."""
    path = request.url.path
    api_key = (request.headers.get("authorization") or "").startswith("Bearer nzf_") and not request.cookies.get(auth.SESSION_COOKIE)
    feed = path.startswith("/api/feeds/")  # a bank, MoMo or mail provider: its secret address is the key
    if request.method in UNSAFE and path.startswith("/api/") and not api_key and not feed:  # a key is not sent by browsers by itself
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
app.include_router(warehouse.router)
app.include_router(orders.router)
app.include_router(production.router)
app.include_router(service.router)
app.include_router(hooks.router)
app.include_router(approvals.router)
app.include_router(assets.router)
app.include_router(currencies.router)
app.include_router(imports.router)
app.include_router(feeds.router)
app.include_router(account_data.router)
# Last: its paths start with /api/{invoices|bills}, which would hide the routes above.
app.include_router(documents.router)
