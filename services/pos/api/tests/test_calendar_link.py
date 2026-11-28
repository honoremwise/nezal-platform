"""The person's Nezal calendar, read from the account service with the platform's key."""

import httpx

from app import calendar_link
from app.config import get_settings

from .conftest import client_for


class Answer:
    def __init__(self, data):
        self.data = data

    def raise_for_status(self):
        return None

    def json(self):
        return self.data


def test_calendar_from_the_account_service(kasha, monkeypatch):
    c = client_for(kasha)
    assert c.get("/api/calendar").json()["available"] is False  # no key: nothing to show
    monkeypatch.setattr(get_settings(), "internal_key", "k" * 32)
    asked = {}

    def fake_get(url, params, headers, timeout):
        asked.update(url=url, params=params, key=headers["X-Nezal-Key"])
        return Answer({"calendar_url": "http://account.localhost/calendar", "due": [{"id": "e1", "title": "Stand-up"}],
                       "upcoming": []})

    monkeypatch.setattr(calendar_link.httpx, "get", fake_get)
    got = c.get("/api/calendar").json()
    assert got["available"] is True and got["due"][0]["title"] == "Stand-up"
    assert asked["url"].endswith("/internal/calendar") and asked["key"] == "k" * 32
    assert asked["params"]["org"] == str(kasha.id)

    def down(*args, **kwargs):
        raise httpx.ConnectError("down")

    monkeypatch.setattr(calendar_link.httpx, "get", down)
    assert c.get("/api/calendar").json()["available"] is False  # the account service is down: the app carries on
    posted = {}
    monkeypatch.setattr(calendar_link.httpx, "post", lambda url, params, headers, timeout: posted.update(params=params))
    c.post("/api/calendar/0b0f7a3e-5c55-4f0a-9d2b-2b6a1f0c7e11/seen")
    assert posted["params"]["event"] == "0b0f7a3e-5c55-4f0a-9d2b-2b6a1f0c7e11"
