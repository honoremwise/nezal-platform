"""Light or dark: chosen once, the same in every Nezal application and on every device."""

from sqlalchemy import select

from app.models import User

from .conftest import enter_code, make_user, sign_in

APP = "http://hr.kasha.localhost"


def test_the_choice_is_kept_on_the_account_and_shared_with_the_apps(client, db):
    assert client.get("/theme").json() == {"theme": "dark"}  # dark navy unless chosen
    make_user(db)
    sign_in(client)
    enter_code(client)
    # An application of the business asks (same site): allowed, with its own origin echoed back.
    pre = client.options("/theme", headers={"Origin": APP, "Access-Control-Request-Method": "PUT"})
    assert pre.headers["access-control-allow-origin"] == APP and "PUT" in pre.headers["access-control-allow-methods"]
    put = client.put("/theme", json={"theme": "light"}, headers={"Origin": APP})
    assert put.status_code == 200 and put.headers["access-control-allow-credentials"] == "true"
    db.expire_all()
    assert db.scalar(select(User)).theme == "light"
    got = client.get("/theme", headers={"Origin": APP})
    assert got.json() == {"theme": "light"} and got.headers["access-control-allow-origin"] == APP
    assert 'data-theme="light"' in client.get("/home?stay=1").text
    # Another site may not change it, nor read it with credentials.
    assert client.put("/theme", json={"theme": "dark"}, headers={"Origin": "https://evil.example"}).status_code == 403
    assert "access-control-allow-origin" not in client.get("/theme", headers={"Origin": "https://evil.example"}).headers
    assert client.put("/theme", json={"theme": "blue"}).status_code == 422


def test_the_applications_servers_read_and_change_it_with_the_internal_key(client, db, monkeypatch):
    from app.config import get_settings

    user = make_user(db)
    monkeypatch.setattr(get_settings(), "internal_key", "k" * 32)
    key = {"X-Nezal-Key": "k" * 32}
    assert client.get("/internal/theme", params={"user": str(user.id)}, headers=key).json() == {"theme": "dark"}
    assert client.put("/internal/theme", params={"user": str(user.id)}, json={"theme": "light"}, headers=key).json() == {"theme": "light"}
    db.expire_all()
    assert db.get(User, user.id).theme == "light"
    assert client.get("/internal/theme", params={"user": str(user.id)}, headers={"X-Nezal-Key": "wrong"}).status_code == 404
