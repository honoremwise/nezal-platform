import base64
import hashlib
import secrets
from datetime import timedelta
from urllib.parse import parse_qs, urlencode, urlsplit

import jwt
from sqlalchemy import select

from app.models import Organization, Subscription, utcnow

from .conftest import enter_code, make_user, sign_in

POS_CALLBACK = "http://pos.umucyo-pharmacy.localhost/auth/callback"


def pkce():
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return verifier, challenge


def authorize_url(challenge, client_id="pos-web", redirect_uri=POS_CALLBACK, **extra):
    params = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": "openid profile email",
        "state": "state-123",
        "nonce": "nonce-456",
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    }
    params.update(extra)
    return "/authorize?" + urlencode(params)


def signed_in(client, db, **kwargs):
    make_user(db, **kwargs)
    sign_in(client)
    enter_code(client)


def get_code(client, challenge, **kwargs):
    response = client.get(authorize_url(challenge, **kwargs), follow_redirects=False)
    assert response.status_code == 302, response.text
    location = response.headers["location"]
    assert location.startswith(kwargs.get("redirect_uri", POS_CALLBACK) + "?")
    query = parse_qs(urlsplit(location).query)
    assert query["state"] == ["state-123"]
    return query["code"][0]


def exchange(client, code, verifier, client_id="pos-web", redirect_uri=POS_CALLBACK):
    return client.post(
        "/token",
        data={
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": redirect_uri,
            "client_id": client_id,
            "code_verifier": verifier,
        },
    )


def public_key(client):
    return jwt.PyJWK(client.get("/jwks.json").json()["keys"][0])


def test_discovery_document(client):
    doc = client.get("/.well-known/openid-configuration").json()
    assert doc["issuer"] == "http://account.localhost"
    assert doc["code_challenge_methods_supported"] == ["S256"]
    assert doc["jwks_uri"].endswith("/jwks.json")


def test_a_member_of_a_subscribed_business_gets_signed_tokens(client, db):
    signed_in(client, db)
    verifier, challenge = pkce()
    code = get_code(client, challenge)
    response = exchange(client, code, verifier)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    body = response.json()

    key = public_key(client)
    access = jwt.decode(body["access_token"], key, algorithms=["RS256"], audience="pos", issuer="http://account.localhost")
    org = db.scalar(select(Organization))
    assert access["org"] == str(org.id)
    assert access["org_slug"] == "umucyo-pharmacy"
    assert access["role"] == "owner"
    assert access["apps"] == ["pos"]
    assert access["email"] == "aline@umucyo.rw"
    assert access["exp"] - access["iat"] == 15 * 60

    id_token = jwt.decode(body["id_token"], key, algorithms=["RS256"], audience="pos-web", issuer="http://account.localhost")
    assert id_token["nonce"] == "nonce-456"

    info = client.get("/userinfo", headers={"Authorization": f"Bearer {body['access_token']}"}).json()
    assert info["org_slug"] == "umucyo-pharmacy" and info["role"] == "owner"


def test_a_code_works_once_and_only_with_the_right_verifier(client, db):
    signed_in(client, db)
    verifier, challenge = pkce()
    code = get_code(client, challenge)
    assert exchange(client, code, "x" * 50).json() == {"error": "invalid_grant"}
    # The failed attempt spent the code.
    assert exchange(client, code, verifier).json() == {"error": "invalid_grant"}

    code = get_code(client, challenge)
    assert exchange(client, code, verifier).status_code == 200
    assert exchange(client, code, verifier).json() == {"error": "invalid_grant"}


def test_a_code_is_bound_to_its_client_and_return_address(client, db):
    signed_in(client, db, apps=("pos", "hr"))
    verifier, challenge = pkce()
    code = get_code(client, challenge)
    other = "http://hr.umucyo-pharmacy.localhost/auth/callback"
    assert exchange(client, code, verifier, client_id="hr-web", redirect_uri=other).json() == {"error": "invalid_grant"}


def test_not_signed_in_goes_to_sign_in_and_comes_back(client, db):
    make_user(db)
    verifier, challenge = pkce()
    url = authorize_url(challenge)
    first = client.get(url, follow_redirects=False)
    assert first.headers["location"].startswith("/login?next=")

    login_page = client.get(first.headers["location"])
    assert 'name="next"' in login_page.text
    next_value = parse_qs(urlsplit(first.headers["location"]).query)["next"][0]
    sign_in(client, next=next_value)
    back = enter_code(client)
    assert back.headers["location"] == next_value
    code = get_code(client, challenge)
    assert exchange(client, code, verifier).status_code == 200


def test_someone_from_another_business_is_refused(client, db):
    make_user(db, email="stranger@else.rw", orgs=("Else Ltd",))
    make_user(db)  # Umucyo Pharmacy, which the stranger is not part of
    sign_in(client, email="stranger@else.rw")
    enter_code(client)
    _, challenge = pkce()
    response = client.get(authorize_url(challenge), follow_redirects=False)
    assert response.status_code == 403
    assert "not a member of Umucyo Pharmacy" in response.text


def test_an_application_the_business_does_not_pay_for_is_refused(client, db):
    signed_in(client, db, apps=("pos",))
    _, challenge = pkce()
    hr = "http://hr.umucyo-pharmacy.localhost/auth/callback"
    response = client.get(authorize_url(challenge, client_id="hr-web", redirect_uri=hr), follow_redirects=False)
    assert response.status_code == 403
    assert "does not use Nezal HR yet" in response.text


def test_an_ended_subscription_is_refused(client, db):
    signed_in(client, db)
    subscription = db.scalar(select(Subscription))
    subscription.status, subscription.ends_at = "trial", utcnow() - timedelta(minutes=1)
    db.commit()
    _, challenge = pkce()
    assert client.get(authorize_url(challenge), follow_redirects=False).status_code == 403


def test_unknown_return_addresses_are_never_used(client, db):
    signed_in(client, db)
    _, challenge = pkce()
    for redirect_uri in (
        "https://evil.example/callback",
        "http://pos.umucyo-pharmacy.localhost.evil.example/auth/callback",
        "http://pos.umucyo-pharmacy.localhost/elsewhere",
    ):
        response = client.get(authorize_url(challenge, redirect_uri=redirect_uri), follow_redirects=False)
        assert response.status_code == 400
        assert "location" not in response.headers
    unknown_client = client.get(authorize_url(challenge, client_id="nope"), follow_redirects=False)
    assert unknown_client.status_code == 400


def test_a_request_without_pkce_is_sent_back_with_an_error(client, db):
    signed_in(client, db)
    response = client.get(authorize_url("", code_challenge_method="plain"), follow_redirects=False)
    assert response.status_code == 302
    assert parse_qs(urlsplit(response.headers["location"]).query)["error"] == ["invalid_request"]


def test_userinfo_needs_a_valid_token(client):
    assert client.get("/userinfo").status_code == 401
    assert client.get("/userinfo", headers={"Authorization": "Bearer not-a-token"}).status_code == 401


def test_home_shows_the_subscribed_applications(client, db):
    signed_in(client, db, apps=("pos", "hr"))
    page = client.get("/home?stay=1").text
    assert "pos.umucyo-pharmacy.localhost" in page and "hr.umucyo-pharmacy.localhost" in page


def test_prompt_login_asks_for_the_password_again(client, db):
    signed_in(client, db)
    verifier, challenge = pkce()
    first = exchange(client, get_code(client, challenge), verifier).json()
    key = public_key(client)
    before = jwt.decode(first["access_token"], key, algorithms=["RS256"], audience="pos", issuer="http://account.localhost")
    assert before["auth_time"] <= before["iat"]

    # An application asks for the password again: the sign-in here ends and the person goes to the sign-in page.
    again = client.get(authorize_url(challenge, prompt="login"), follow_redirects=False)
    next_value = parse_qs(urlsplit(again.headers["location"]).query)["next"][0]
    assert again.headers["location"].startswith("/login?next=") and "prompt" not in next_value
    assert client.get(authorize_url(challenge), follow_redirects=False).headers["location"].startswith("/login?")
    sign_in(client, next=next_value)
    enter_code(client)
    after = jwt.decode(exchange(client, get_code(client, challenge), verifier).json()["access_token"], key, algorithms=["RS256"],
                       audience="pos", issuer="http://account.localhost")
    assert after["auth_time"] >= before["auth_time"]
