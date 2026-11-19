from datetime import timedelta

from sqlalchemy import select

from app import mailer
from app.models import LoginChallenge, User, UserSession, utcnow
from app.web import SESSION_COOKIE

from .conftest import csrf_of, enter_code, last_code, make_user, sign_in


def test_wrong_password_and_unknown_email_get_the_same_answer(client, db):
    make_user(db)
    wrong = sign_in(client, password="nope nope nope")
    unknown = sign_in(client, email="nobody@nowhere.rw")
    assert wrong.status_code == unknown.status_code == 400
    assert "Email or password is incorrect." in wrong.text
    assert "Email or password is incorrect." in unknown.text
    assert mailer.OUTBOX == []


def test_five_failures_lock_the_account_for_a_while(client, db):
    user = make_user(db)
    for _ in range(5):
        sign_in(client, password="wrong password!")
    locked = sign_in(client)
    assert locked.status_code == 429
    db.expire_all()
    assert db.get(User, user.id).locked_until > utcnow()


def test_password_then_emailed_code_signs_in(client, db):
    make_user(db)
    first = sign_in(client)
    assert first.status_code == 303 and first.headers["location"] == "/verify"
    assert "a•••@umucyo.rw" in client.get("/verify").text
    assert client.get("/home", follow_redirects=False).headers["location"] == "/login"

    done = enter_code(client)
    assert done.status_code == 303 and done.headers["location"] == "/home"
    assert "Umucyo Pharmacy" in client.get("/home?stay=1").text


def test_the_stored_code_is_a_hash_not_the_code(client, db):
    make_user(db)
    sign_in(client)
    code = mailer.OUTBOX[-1].get_content()
    challenge = db.scalar(select(LoginChallenge))
    assert challenge.code_hash not in code and len(challenge.code_hash) == 64


def test_wrong_codes_are_counted_and_five_end_the_attempt(client, db):
    make_user(db)
    sign_in(client)
    real = last_code()
    wrong = "000000" if real != "000000" else "111111"
    for _ in range(5):
        assert enter_code(client, code=wrong).status_code == 400
    after = enter_code(client, code=real)
    assert after.headers["location"] == "/login?notice=too_many"


def test_an_expired_code_does_not_work(client, db):
    make_user(db)
    sign_in(client)
    challenge = db.scalar(select(LoginChallenge))
    challenge.expires_at = utcnow() - timedelta(seconds=1)
    db.commit()
    token = csrf_of(client, "/login")
    response = client.post("/verify", data={"code": "123456", "csrf": token}, follow_redirects=False)
    assert response.headers["location"] == "/login?notice=expired"


def test_resend_waits_then_only_the_newest_code_works(client, db):
    make_user(db)
    sign_in(client)
    first_code = mailer.OUTBOX[-1].get_content()
    token = csrf_of(client, "/verify")
    too_soon = client.post("/verify/resend", data={"csrf": token}, follow_redirects=False)
    assert too_soon.status_code == 429

    challenge = db.scalar(select(LoginChallenge))
    challenge.created_at = utcnow() - timedelta(minutes=1)
    db.commit()
    resent = client.post("/verify/resend", data={"csrf": token}, follow_redirects=False)
    assert resent.headers["location"] == "/verify?notice=resent"
    assert len(mailer.OUTBOX) == 2
    import re

    old = re.search(r"\b(\d{6})\b", first_code).group(1)
    new = re.search(r"\b(\d{6})\b", mailer.OUTBOX[-1].get_content()).group(1)
    if old != new:
        assert enter_code(client, code=old).status_code == 400
    assert enter_code(client, code=new).headers["location"] == "/home"


def test_trusted_device_skips_the_code_next_time(client, db):
    make_user(db)
    sign_in(client)
    enter_code(client, trust="on")
    token = csrf_of(client, "/home?stay=1")
    client.post("/logout", data={"csrf": token})
    mailer.OUTBOX.clear()

    again = sign_in(client)
    assert again.headers["location"] == "/home"
    assert mailer.OUTBOX == []


def test_sign_out_ends_the_session_on_the_server(client, db):
    make_user(db)
    sign_in(client)
    enter_code(client)
    cookie = client.cookies.get(SESSION_COOKIE)
    token = csrf_of(client, "/home?stay=1")
    out = client.post("/logout", data={"csrf": token}, follow_redirects=False)
    assert out.headers["location"] == "/login?notice=signed_out"
    assert db.scalar(select(UserSession)).revoked_at is not None
    client.cookies.set(SESSION_COOKIE, cookie)
    assert client.get("/home", follow_redirects=False).headers["location"] == "/login"


def test_choosing_between_businesses(client, db):
    make_user(db, orgs=("Umucyo Pharmacy", "Inzozi Cafe"))
    other = make_user(db, email="someone@else.rw", orgs=("Not Yours Ltd",))
    sign_in(client)
    assert enter_code(client).headers["location"] == "/choose-organization"
    assert client.get("/home", follow_redirects=False).headers["location"] == "/choose-organization"

    page = client.get("/choose-organization")
    assert "Umucyo Pharmacy" in page.text and "Inzozi Cafe" in page.text
    assert "Not Yours Ltd" not in page.text

    token = csrf_of(client, "/choose-organization")
    foreign = other.memberships[0].organization_id
    refused = client.post("/choose-organization", data={"organization_id": str(foreign), "csrf": token})
    assert refused.status_code == 404

    mine = db.scalar(select(User).where(User.email == "aline@umucyo.rw")).memberships[1].organization_id
    chosen = client.post(
        "/choose-organization", data={"organization_id": str(mine), "csrf": token}, follow_redirects=False
    )
    assert chosen.headers["location"] == "/home"
    assert "Inzozi Cafe" in client.get("/home?stay=1").text
