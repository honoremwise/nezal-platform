import re
from datetime import timedelta

from sqlalchemy import select

from app import mailer
from app.models import PasswordReset, User, UserSession, utcnow

from .conftest import PASSWORD, csrf_of, enter_code, make_user, sign_in


def ask_reset(client, email="aline@umucyo.rw"):
    token = csrf_of(client, "/forgot-password")
    return client.post("/forgot-password", data={"email": email, "csrf": token})


def link_token() -> str:
    return re.search(r"token=([A-Za-z0-9_\-]+)", mailer.OUTBOX[-1].get_content()).group(1)


def test_forgot_password_answers_the_same_for_unknown_emails(client, db):
    make_user(db)
    unknown = ask_reset(client, "nobody@nowhere.rw")
    assert unknown.status_code == 200 and "If an account uses that email" in unknown.text
    assert mailer.OUTBOX == []
    known = ask_reset(client)
    assert "If an account uses that email" in known.text
    assert len(mailer.OUTBOX) == 1


def test_reset_changes_password_signs_out_everywhere_and_works_once(client, db):
    user = make_user(db)
    sign_in(client)
    enter_code(client)
    assert db.scalar(select(UserSession)).revoked_at is None

    ask_reset(client)
    token = link_token()
    assert token not in {r.token_hash for r in db.scalars(select(PasswordReset))}
    assert client.get(f"/reset-password?token={token}").status_code == 200

    form = csrf_of(client, f"/reset-password?token={token}")
    mismatch = client.post(
        "/reset-password",
        data={"token": token, "password": "a brand new phrase", "confirm": "different", "csrf": form},
    )
    assert mismatch.status_code == 400

    done = client.post(
        "/reset-password",
        data={"token": token, "password": "a brand new phrase", "confirm": "a brand new phrase", "csrf": form},
        follow_redirects=False,
    )
    assert done.headers["location"] == "/login?notice=password_changed"
    db.expire_all()
    assert db.scalar(select(UserSession)).revoked_at is not None
    assert sign_in(client, password=PASSWORD).status_code == 400
    assert sign_in(client, password="a brand new phrase").status_code == 303

    again = client.post(
        "/reset-password",
        data={"token": token, "password": "another new phrase", "confirm": "another new phrase", "csrf": form},
    )
    assert again.status_code == 400
    assert db.get(User, user.id) is not None


def test_an_expired_reset_link_is_refused(client, db):
    make_user(db)
    ask_reset(client)
    token = link_token()
    reset = db.scalar(select(PasswordReset))
    reset.expires_at = utcnow() - timedelta(seconds=1)
    db.commit()
    page = client.get(f"/reset-password?token={token}")
    assert page.status_code == 400 and "not valid any more" in page.text


def test_language_switch_shows_french_and_falls_back_to_english(client):
    assert "Welcome back" in client.get("/login").text
    client.get("/lang/fr?next=/login")
    assert "Bon retour" in client.get("/login").text
    client.get("/lang/rw?next=/login")
    page = client.get("/login")
    assert 'lang="rw"' in page.text and "Welcome back" in page.text  # Kinyarwanda texts not written yet


def test_language_switch_never_redirects_to_another_site(client):
    for target in ("https://evil.example", "//evil.example", "/\\evil.example"):
        response = client.get(f"/lang/fr?next={target}", follow_redirects=False)
        assert response.headers["location"] == "/login"
    assert client.get("/lang/xx?next=/login", follow_redirects=False).headers["location"] == "/login"
