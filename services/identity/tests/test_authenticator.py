"""An authenticator app as the second sign-in step, with the emailed code still available."""

import re
from datetime import timedelta

from sqlalchemy import select

from app import mailer, totp
from app.models import AuditLog, User, utcnow

from .conftest import PASSWORD, csrf_of, enter_code, make_user, sign_in


def signed_in(client, db):
    user = make_user(db)
    sign_in(client)
    enter_code(client)
    mailer.OUTBOX.clear()
    return user


def add_app(client) -> str:
    page = client.get("/security/authenticator").text
    secret = re.search(r'class="secret-key">([A-Z2-7 ]+)<', page).group(1).replace(" ", "")
    assert "<svg" in page  # the QR code
    return secret


def test_adding_the_app_then_signing_in_with_its_code_or_by_email(client, db):
    user = signed_in(client, db)
    assert "Add an authenticator app" in client.get("/security").text
    secret = add_app(client)

    token = csrf_of(client, "/security/authenticator")
    wrong = client.post("/security/authenticator", data={"code": "000000" if totp.code(secret, totp.step_of(utcnow())) != "000000" else "111111", "csrf": token})
    assert wrong.status_code == 400 and "That code is not right" in wrong.text
    now_code = totp.code(secret, totp.step_of(utcnow()))
    done = client.post("/security/authenticator", data={"code": now_code, "csrf": token}, follow_redirects=False)
    assert done.headers["location"] == "/security?notice=app_added"
    db.expire_all()
    user = db.get(User, user.id)
    assert user.totp_added_at and user.totp_secret and secret not in user.totp_secret  # stored encrypted
    assert "authenticator app was added" in mailer.OUTBOX[-1]["Subject"]
    assert db.scalar(select(AuditLog).where(AuditLog.action == "security.authenticator_added"))

    # Signing in again: no email is sent; the app's code is asked for. The setup code cannot be used again.
    client.cookies.clear()
    mailer.OUTBOX.clear()
    sign_in(client)
    page = client.get("/verify").text
    assert "Open your authenticator app" in page and "Email me a code instead" in page and mailer.OUTBOX == []
    assert enter_code(client, code=now_code).status_code == 400
    later = utcnow() + timedelta(seconds=31)
    import app.totp as module

    real = module.step_of
    module.step_of = lambda moment: real(later)
    try:
        good = totp.code(secret, real(later))
        assert enter_code(client, code=good).status_code == 303
        # The same code never works twice, even for another sign-in.
        client.cookies.clear()
        sign_in(client)
        assert enter_code(client, code=good).status_code == 400
    finally:
        module.step_of = real

    # No phone: an emailed code instead, and back to the app.
    mailer.OUTBOX.clear()
    token = csrf_of(client, "/verify")
    switched = client.post("/verify/resend", data={"csrf": token}, follow_redirects=False)
    assert switched.headers["location"] == "/verify?notice=sent_email" and len(mailer.OUTBOX) == 1
    page = client.get("/verify?notice=sent_email").text
    assert "Check your email" in page and "Use my authenticator app instead" in page
    assert enter_code(client).status_code == 303


def test_removing_the_app_needs_the_password(client, db):
    user = signed_in(client, db)
    secret = add_app(client)
    token = csrf_of(client, "/security/authenticator")
    client.post("/security/authenticator", data={"code": totp.code(secret, totp.step_of(utcnow())), "csrf": token})
    token = csrf_of(client, "/security")
    refused = client.post("/security/authenticator/remove", data={"password": "not it", "csrf": token})
    assert refused.status_code == 400 and "That password is not right." in refused.text
    removed = client.post("/security/authenticator/remove", data={"password": PASSWORD, "csrf": token}, follow_redirects=False)
    assert removed.headers["location"] == "/security?notice=app_removed"
    db.expire_all()
    assert db.get(User, user.id).totp_added_at is None
    assert "was removed" in mailer.OUTBOX[-1]["Subject"]
    client.cookies.clear()
    mailer.OUTBOX.clear()
    sign_in(client)
    assert len(mailer.OUTBOX) == 1  # back to emailed codes


def test_the_security_page_needs_a_session(client, db):
    assert client.get("/security", follow_redirects=False).headers["location"] == "/login?next=/security"
