"""Sign-ins per browser, who is online, and owners signing someone out (who must then type the password again)."""

import time
import uuid
from urllib.parse import parse_qs, urlsplit

import jwt
from fastapi.testclient import TestClient

from app import auth
from app.main import app

from .conftest import client_for
from .test_hr import hire
from .test_signin import KEY


def sign_in(monkeypatch, org_id, sub, email, role="owner", auth_time=None, prompt_seen=None):
    now = int(time.time())
    claims = {"iss": "http://account.localhost", "aud": "hr", "sub": sub, "iat": now, "exp": now + 900, "org": str(org_id),
              "org_slug": "kasha", "org_name": "Kasha Rwanda", "role": role, "apps": ["hr"], "name": email.split("@")[0].title(),
              "email": email, "locale": "en", "auth_time": auth_time or now}
    monkeypatch.setattr(auth, "fetch_tokens", lambda code, uri, verifier: {"access_token": jwt.encode(claims, KEY, algorithm="RS256")})
    monkeypatch.setattr(auth, "signing_key", lambda token: KEY.public_key())
    client = TestClient(app, base_url="http://hr.kasha.localhost")
    login = client.get("/auth/login", params={"next": "/"}, follow_redirects=False)
    asked = {k: v[0] for k, v in parse_qs(urlsplit(login.headers["location"]).query).items()}
    if prompt_seen is not None:
        prompt_seen.append(asked.get("prompt"))
    back = client.get("/auth/callback", params={"code": "c", "state": asked["state"]}, follow_redirects=False)
    return client, back


def test_online_sessions_and_signing_out(kasha, monkeypatch):
    c = client_for(kasha)
    eric = hire(c, email="eric@kasha.rw")
    owner_sub, eric_sub = str(uuid.uuid4()), str(uuid.uuid4())
    owner, _ = sign_in(monkeypatch, kasha.id, owner_sub, "aline@kasha.rw")
    owner.headers["X-CSRF-Token"] = owner.cookies.get(auth.CSRF_COOKIE)
    me, back = sign_in(monkeypatch, kasha.id, eric_sub, "eric@kasha.rw", role="member")
    assert back.status_code == 302 and me.get("/api/me").status_code == 200

    assert eric["id"] in owner.get("/api/presence").json()["online"]
    rows = owner.get("/api/sessions").json()
    mine = next(r for r in rows if r["email"] == "eric@kasha.rw")
    assert mine["online"] and mine["employee_id"] == eric["id"] and not mine["current"]
    assert next(r for r in rows if r["email"] == "aline@kasha.rw")["current"]
    assert me.get("/api/sessions").json()["detail"]["code"] == "owners_only"
    assert owner.post(f"/api/sessions/users/{owner_sub}/end").json()["detail"]["code"] == "not_yourself"

    # Signed out: the next call says so, and coming back needs the password again.
    assert owner.post(f"/api/sessions/users/{eric_sub}/end").json() == {"ended": 1}
    assert me.get("/api/me").json()["detail"]["code"] == "session_ended"
    assert eric["id"] not in owner.get("/api/presence").json()["online"]
    _, again = sign_in(monkeypatch, kasha.id, eric_sub, "eric@kasha.rw", role="member", auth_time=int(time.time()) - 60)
    assert again.headers["location"].startswith("/auth/login?") and "again=1" in again.headers["location"]
    seen = []
    later, ok = sign_in(monkeypatch, kasha.id, eric_sub, "eric@kasha.rw", role="member", auth_time=int(time.time()) + 1, prompt_seen=seen)
    assert ok.headers["location"] == "/" and later.get("/api/me").status_code == 200
    forced = TestClient(app, base_url="http://hr.kasha.localhost").get("/auth/login", params={"again": "1"}, follow_redirects=False)
    assert "prompt=login" in forced.headers["location"]
    ended = next(r for r in owner.get("/api/sessions").json() if r["email"] == "eric@kasha.rw" and r["ended_at"])
    assert ended["ended_by"] == "Aline"
