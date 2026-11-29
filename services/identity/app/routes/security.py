"""Sign-in security: a person adds an authenticator app (Google Authenticator, Microsoft Authenticator, Authy...)
or removes it. With an app, signing in asks for its code; an emailed code stays available at any time, so a lost
phone never locks anyone out. Both changes are emailed to the person.
"""

from fastapi import APIRouter, Depends, Form, Request
from sqlalchemy.orm import Session

from .. import i18n, mailer, totp
from ..db import get_db
from ..models import utcnow
from ..security import sign, unsign, verify_password
from ..services import audit
from ..web import check_csrf, current_session, redirect, render, set_cookie

router = APIRouter()
SETUP_COOKIE = "nezal_totp_setup"
SETUP_SECONDS = 600


def _tell(user, what: str) -> None:
    t = i18n.translator(user.locale)
    mailer.send(user.email, t(f"email.totp_{what}.subject"), t(f"email.totp_{what}.body", name=user.full_name))


@router.get("/security")
def security_page(request: Request, db: Session = Depends(get_db)):
    session = current_session(request, db)
    if session is None:
        return redirect("/login?next=/security")
    return render(request, "security.html", user=session.user, notice=request.query_params.get("notice"))


@router.get("/security/authenticator")
def setup_page(request: Request, db: Session = Depends(get_db)):
    session = current_session(request, db)
    if session is None:
        return redirect("/login?next=/security")
    if session.user.totp_added_at:
        return redirect("/security")
    held = unsign("totp_setup", request.cookies.get(SETUP_COOKIE), SETUP_SECONDS)
    secret = totp.open_sealed(held["s"]) if held and held.get("u") == str(session.user.id) else totp.new_secret()
    response = render(request, "security.html", user=session.user, setup=True, secret=" ".join(secret[i:i + 4] for i in range(0, len(secret), 4)),
                      qr=totp.qr_svg(totp.uri(session.user.email, secret)))
    set_cookie(response, SETUP_COOKIE, sign("totp_setup", {"u": str(session.user.id), "s": totp.seal(secret)}), max_age=SETUP_SECONDS)
    return response


@router.post("/security/authenticator")
def confirm_setup(request: Request, db: Session = Depends(get_db), code: str = Form(""), csrf: str = Form("")):
    check_csrf(request, csrf)
    session = current_session(request, db)
    if session is None:
        return redirect("/login?next=/security")
    user = session.user
    held = unsign("totp_setup", request.cookies.get(SETUP_COOKIE), SETUP_SECONDS)
    if user.totp_added_at:
        return redirect("/security")
    if not held or held.get("u") != str(user.id):
        return redirect("/security?notice=setup_expired")
    secret = totp.open_sealed(held["s"])
    step = totp.verify(secret, code, utcnow(), 0)
    if step is None:
        return render(request, "security.html", 400, user=user, setup=True, error="security.wrong_code",
                      secret=" ".join(secret[i:i + 4] for i in range(0, len(secret), 4)),
                      qr=totp.qr_svg(totp.uri(user.email, secret)))
    user.totp_secret, user.totp_added_at, user.totp_last_step = totp.seal(secret), utcnow(), step
    audit(db, user, "security.authenticator_added", user.email)
    db.commit()
    _tell(user, "added")
    response = redirect("/security?notice=app_added")
    response.delete_cookie(SETUP_COOKIE, path="/")
    return response


@router.post("/security/authenticator/remove")
def remove_app(request: Request, db: Session = Depends(get_db), password: str = Form(""), csrf: str = Form("")):
    check_csrf(request, csrf)
    session = current_session(request, db)
    if session is None:
        return redirect("/login?next=/security")
    user = session.user
    if not user.totp_added_at:
        return redirect("/security")
    if not verify_password(user.password_hash, password):
        return render(request, "security.html", 400, user=user, error="security.wrong_password")
    user.totp_secret, user.totp_added_at = None, None
    audit(db, user, "security.authenticator_removed", user.email)
    db.commit()
    _tell(user, "removed")
    return redirect("/security?notice=app_removed")
