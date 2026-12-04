"""Dark (the default) or light, chosen once for every Nezal application and every device the person signs in on.

The applications live on other addresses of the same domain (hr.<business>.<domain>...): they read and change the
choice here with the person's account cookie (same site), so these answers carry CORS headers for those addresses
only. The choice is also kept in a cookie, so account pages show it before anyone signs in on the device."""

from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_db
from ..web import current_session

router = APIRouter()
THEME_COOKIE = "nezal_theme"
THEMES = ("light", "dark")


def theme_of(request: Request) -> str:
    value = request.cookies.get(THEME_COOKIE)
    return value if value in THEMES else "dark"


def keep_theme(response: Response, theme: str) -> None:
    response.set_cookie(THEME_COOKIE, theme, max_age=400 * 86400, secure=get_settings().cookie_secure, samesite="lax",
                        path="/")


def _origin(request: Request) -> str | None:
    """The asking page's origin when it is one of Nezal's own addresses."""
    origin = request.headers.get("origin")
    if not origin:
        return None
    parts = urlsplit(origin)
    base = get_settings().base_domain.lower()
    host = (parts.hostname or "").lower()
    if parts.scheme in ("http", "https") and (host == base or host.endswith("." + base)):
        return origin
    return None


def _cors(request: Request, response: Response) -> Response:
    origin = _origin(request)
    if origin:
        response.headers["Access-Control-Allow-Origin"] = origin
        response.headers["Access-Control-Allow-Credentials"] = "true"
        response.headers["Vary"] = "Origin"
    return response


@router.options("/theme")
def theme_preflight(request: Request):
    response = _cors(request, Response(status_code=204))
    if _origin(request):
        response.headers["Access-Control-Allow-Methods"] = "GET, PUT"
        response.headers["Access-Control-Allow-Headers"] = "Content-Type"
        response.headers["Access-Control-Max-Age"] = "600"
    return response


@router.get("/theme")
def get_theme(request: Request, db: Session = Depends(get_db)):
    session = current_session(request, db)
    theme = session.user.theme if session is not None else theme_of(request)
    response = _cors(request, JSONResponse({"theme": theme}, headers={"Cache-Control": "no-store"}))
    if theme != request.cookies.get(THEME_COOKIE):
        keep_theme(response, theme)
    return response


class ThemeIn(BaseModel):
    theme: str = Field(pattern="^(light|dark)$")


@router.put("/theme")
def set_theme(data: ThemeIn, request: Request, db: Session = Depends(get_db)):
    """Only from Nezal's own pages (the Origin header) and as JSON, so no other site can change it."""
    own = get_settings().public_url.rstrip("/")
    if request.headers.get("origin") not in (None, own) and _origin(request) is None:
        raise HTTPException(status_code=403)
    session = current_session(request, db)
    if session is not None:
        session.user.theme = data.theme
        db.commit()
    response = _cors(request, JSONResponse({"theme": data.theme}))
    keep_theme(response, data.theme)
    return response


# ---------- for the applications' servers (each app's /api/theme asks here with the internal key) ----------

@router.get("/internal/theme")
def theme_for_app(request: Request, user: str, db: Session = Depends(get_db)):
    import uuid

    from ..models import User
    from .calendar import _app

    _app(request)
    u = db.get(User, uuid.UUID(user))
    return {"theme": u.theme if u else "dark"}


@router.put("/internal/theme")
def set_theme_for_app(data: ThemeIn, request: Request, user: str, db: Session = Depends(get_db)):
    import uuid

    from ..models import User
    from .calendar import _app

    _app(request)
    u = db.get(User, uuid.UUID(user))
    if u is None:
        raise HTTPException(status_code=404)
    u.theme = data.theme
    db.commit()
    return {"theme": u.theme}
