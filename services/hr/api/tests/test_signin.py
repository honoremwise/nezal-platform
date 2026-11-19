"""Signing in through Nezal, with Nezal replaced by a local key."""

import time
import uuid
from urllib.parse import parse_qs, urlsplit

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from app import auth
from app.main import app

KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def nezal_token(org_id, slug="kasha", apps=("hr",), role="owner", **extra):
    now = int(time.time())
    claims = {"iss": "http://account.localhost", "aud": "hr", "sub": str(uuid.uuid4()), "iat": now, "exp": now + 900,
              "org": str(org_id), "org_slug": slug, "org_name": "Kasha Rwanda", "role": role, "apps": list(apps),
              "name": "Aline Uwase", "email": "aline@kasha.rw", "locale": "rw", **extra}
    return jwt.encode(claims, KEY, algorithm="RS256")


@pytest.fixture
def nezal(monkeypatch):
    """Pretend to be Nezal: remember what was asked, answer with a signed token."""
    seen = {}
    answer = {"org_id": uuid.uuid4(), "apps": ("hr",), "slug": "kasha"}

    def fetch_tokens(code, redirect_uri, verifier):
        seen.update(code=code, redirect_uri=redirect_uri, verifier=verifier)
        return {"access_token": nezal_token(answer["org_id"], answer["slug"], answer["apps"])}

    monkeypatch.setattr(auth, "fetch_tokens", fetch_tokens)
    monkeypatch.setattr(auth, "signing_key", lambda token: KEY.public_key())
    return seen, answer


def start(client):
    response = client.get("/auth/login", params={"next": "/employees"}, follow_redirects=False)
    assert response.status_code == 302
    target = urlsplit(response.headers["location"])
    assert f"{target.scheme}://{target.netloc}{target.path}" == "http://account.localhost/authorize"
    return {k: v[0] for k, v in parse_qs(target.query).items()}


def test_sign_in_through_nezal(nezal):
    seen, answer = nezal
    client = TestClient(app, base_url="http://hr.kasha.localhost")
    assert client.get("/api/me").status_code == 401

    asked = start(client)
    assert asked["client_id"] == "hr-web" and asked["code_challenge_method"] == "S256"
    assert asked["redirect_uri"] == "http://hr.kasha.localhost/auth/callback"

    back = client.get("/auth/callback", params={"code": "abc", "state": asked["state"]}, follow_redirects=False)
    assert back.status_code == 302 and back.headers["location"] == "/employees"
    assert seen["code"] == "abc" and auth.challenge_for(seen["verifier"]) == asked["code_challenge"]

    me = client.get("/api/me").json()
    assert me["business"]["name"] == "Kasha Rwanda" and me["role"] == "owner" and me["user"]["locale"] == "rw"
    types = client.get("/api/leave/types").json()
    assert types[0]["name"] == "Annual leave" and types[0]["days_per_year"] == 18  # a new business gets leave types


def test_refused_when_the_business_does_not_use_hr(nezal):
    _, answer = nezal
    answer["apps"] = ("pos",)
    client = TestClient(app, base_url="http://hr.kasha.localhost")
    asked = start(client)
    back = client.get("/auth/callback", params={"code": "abc", "state": asked["state"]}, follow_redirects=False)
    assert back.status_code == 403 and client.get("/api/me").status_code == 401


def test_a_token_for_another_business_is_refused(nezal):
    _, answer = nezal
    answer["slug"] = "simba"
    client = TestClient(app, base_url="http://hr.kasha.localhost")
    asked = start(client)
    back = client.get("/auth/callback", params={"code": "abc", "state": asked["state"]}, follow_redirects=False)
    assert back.status_code == 403


def test_the_state_must_match(nezal):
    client = TestClient(app, base_url="http://hr.kasha.localhost")
    start(client)
    back = client.get("/auth/callback", params={"code": "abc", "state": "forged"}, follow_redirects=False)
    assert back.status_code == 400


def test_a_session_only_works_on_its_own_address(kasha):
    from .conftest import client_for

    client = client_for(kasha)
    assert client.get("/api/me").status_code == 200
    other = TestClient(app, base_url="http://hr.simba.localhost")
    other.cookies = client.cookies
    assert other.get("/api/me").status_code == 401


def test_unknown_address():
    client = TestClient(app, base_url="http://localhost")
    assert client.get("/auth/login", follow_redirects=False).status_code == 404


def test_staff_made_hr_manager_manage_hr(nezal, monkeypatch):
    seen, answer = nezal

    def fetch_tokens(code, redirect_uri, verifier):
        return {"access_token": nezal_token(answer["org_id"], answer["slug"], ("hr",), role="member", app_role="manager")}

    monkeypatch.setattr(auth, "fetch_tokens", fetch_tokens)
    client = TestClient(app, base_url="http://hr.kasha.localhost")
    asked = start(client)
    client.get("/auth/callback", params={"code": "abc", "state": asked["state"]})
    me = client.get("/api/me").json()
    assert me["role"] == "member" and me["can_manage"] is True
    assert client.get("/api/employees").status_code == 200
