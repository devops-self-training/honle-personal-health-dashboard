"""Single sign-on against a fake identity provider with its own signing key."""

import json
import time
from urllib.parse import parse_qs, urlparse

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from app import auth, avatars, oidc
from app.config import get_settings
from app.db import system_session
from app.models import User, UserIdentity

ISSUER = "https://sso.example.test"
OWNER = "owner@example.test"
KEYS = {kid: rsa.generate_private_key(public_exponent=65537, key_size=2048) for kid in ("a", "b", "stranger")}


class Provider:
    """`claims` change the next ID token; `signed_by` and `header` change how it is signed."""

    def __init__(self):
        self.published = ["a"]
        self.signed_by = "a"
        self.claims: dict = {}
        self.issuer = ISSUER
        self.token_status = 200
        self.exchanged: dict = {}
        self.nonce = ""

    def get(self, url, timeout):
        if url.endswith("/.well-known/openid-configuration"):
            body = {"issuer": self.issuer, "authorization_endpoint": f"{ISSUER}/auth", "token_endpoint": f"{ISSUER}/token", "jwks_uri": f"{ISSUER}/keys"}
        else:
            to_jwk = jwt.algorithms.RSAAlgorithm.to_jwk
            body = {"keys": [{**json.loads(to_jwk(KEYS[k].public_key())), "kid": k, "alg": "RS256", "use": "sig"} for k in self.published]}
        return httpx.Response(200, json=body, request=httpx.Request("GET", url))

    def post(self, url, data, auth, timeout):
        self.exchanged = {**data, "auth": auth}
        return httpx.Response(self.token_status, json={"id_token": self.token()})

    def token(self) -> str:
        now = int(time.time())
        claims = {"iss": ISSUER, "aud": "health", "sub": "s1", "iat": now, "exp": now + 300, "nonce": self.nonce, "email": OWNER, "email_verified": True, "name": "Owner"}
        claims = {k: v for k, v in {**claims, **self.claims}.items() if v is not None}
        if self.signed_by == "none":
            return jwt.encode(claims, None, algorithm="none", headers={"kid": "a"})
        if self.signed_by == "hmac":
            return jwt.encode(claims, "x" * 32, algorithm="HS256", headers={"kid": "a"})
        return jwt.encode(claims, KEYS[self.signed_by], algorithm="RS256", headers={"kid": "a" if self.signed_by == "stranger" else self.signed_by})


@pytest.fixture()
def provider(client, monkeypatch):
    for key, value in {"OIDC_ISSUER": ISSUER, "OIDC_CLIENT_ID": "health", "OIDC_CLIENT_SECRET": "secret"}.items():
        monkeypatch.setenv(key, value)
    get_settings.cache_clear()
    oidc._cache.clear()
    p = Provider()
    monkeypatch.setattr(oidc.httpx, "get", p.get)
    monkeypatch.setattr(oidc.httpx, "post", p.post)
    client.follow_redirects = False
    yield p
    get_settings.cache_clear()


def sign_in(client, provider, **callback) -> str:
    """Go through the whole flow and return where the browser ends up."""
    r = client.get("/api/auth/login/sso")
    assert r.status_code == 303, r.text
    query = {k: v[0] for k, v in parse_qs(urlparse(r.headers["location"]).query).items()}
    provider.nonce = query.get("nonce", "")
    params = {"code": "code", "state": query.get("state", ""), **callback}
    return client.get("/api/auth/callback", params=params).headers["location"]


def signed_in(client) -> bool:
    return client.get("/api/auth/me").status_code == 200


def test_sign_in_links_the_invited_email(client, provider):
    assert client.get("/api/auth/methods").json() == {"sso": True, "password": True}
    assert sign_in(client, provider) == "/"
    me = client.get("/api/auth/me").json()
    assert (me["email"], me["name"], me["role"]) == (OWNER, "Owner", "admin")
    assert auth.FLOW_COOKIE not in client.cookies
    # PKCE and client authentication.
    assert provider.exchanged["auth"] == ("health", "secret") and len(provider.exchanged["code_verifier"]) >= 43
    assert provider.exchanged["redirect_uri"] == "https://example.test/api/auth/callback"

    # From now on the subject counts, not the email.
    provider.claims = {"email": "renamed@example.test", "email_verified": False}
    client.cookies.clear()
    assert sign_in(client, provider) == "/" and signed_in(client)


def test_authorization_request(client, provider):
    query = parse_qs(urlparse(client.get("/api/auth/login/sso").headers["location"]).query)
    assert query["code_challenge_method"] == ["S256"] and query["response_type"] == ["code"] and query["scope"] == ["openid email profile"]


def test_two_identities_one_user(client, provider):
    assert sign_in(client, provider) == "/"
    provider.claims = {"sub": "s2", "email": "OWNER@example.test"}
    assert sign_in(client, provider) == "/"
    with system_session() as db:
        assert {(i.subject, i.user_id) for i in db.query(UserIdentity)} == {("s1", 1), ("s2", 1)}
        assert db.query(User).count() == 1


@pytest.mark.parametrize(
    "claims",
    [
        {"email": "stranger@example.test"},
        {"email_verified": False},
        {"email_verified": None},
        {"email_verified": "false"},
        {"email_verified": "true"},
        {"email": None},
    ],
)
def test_only_verified_invited_emails(client, provider, claims):
    provider.claims = claims
    assert sign_in(client, provider) == "/?login_error=not_invited"
    assert not signed_in(client)
    with system_session() as db:
        assert db.query(UserIdentity).count() == 0


def test_disabled_user_cannot_sign_in(client, provider):
    assert sign_in(client, provider) == "/"
    for subject in ("s1", "s2"):  # A linked identity and a new one.
        with system_session() as db:
            db.get(User, 1).active = False
            db.commit()
        provider.claims = {"sub": subject}
        assert sign_in(client, provider) == "/?login_error=not_invited"


@pytest.mark.parametrize(
    "claims",
    [
        {"iss": "https://evil.example.test"},
        {"aud": "argo-cd"},
        {"nonce": "other"},
        {"nonce": None},
        {"exp": int(time.time()) - 3600},
        {"exp": None},
        {"sub": None},
    ],
)
def test_bad_tokens_are_rejected(client, provider, claims):
    provider.claims = claims
    assert sign_in(client, provider) == "/?login_error=failed"
    assert not signed_in(client)


@pytest.mark.parametrize("signed_by", ["stranger", "none", "hmac", "b"])
def test_bad_signatures_are_rejected(client, provider, signed_by):
    provider.signed_by = signed_by
    assert sign_in(client, provider) == "/?login_error=failed"
    assert not signed_in(client)


def test_new_signing_key_is_picked_up(client, provider):
    assert sign_in(client, provider) == "/"
    provider.published, provider.signed_by = ["a", "b"], "b"
    assert sign_in(client, provider) == "/"


def test_state_and_cookie_are_checked(client, provider):
    assert sign_in(client, provider, state="other") == "/?login_error=failed"
    assert sign_in(client, provider, state="é") == "/?login_error=failed"
    assert sign_in(client, provider, code="") == "/?login_error=cancelled"
    # Without the cookie of the browser that started, a callback link does nothing.
    client.cookies.clear()
    assert client.get("/api/auth/callback", params={"code": "c", "state": "s"}).headers["location"] == "/?login_error=expired"
    # A session cookie is signed with the same key but is not a sign-in in progress.
    client.cookies.set(auth.FLOW_COOKIE, auth._serializer().dumps({"uid": 1}))
    assert client.get("/api/auth/callback", params={"code": "c", "state": "s"}).headers["location"] == "/?login_error=expired"


def test_provider_problems(client, provider):
    provider.token_status = 400
    assert sign_in(client, provider) == "/?login_error=failed"
    provider.issuer = "https://evil.example.test"
    oidc._cache.clear()
    assert client.get("/api/auth/login/sso").headers["location"] == "/?login_error=unavailable"


def test_sso_is_off_without_settings(client):
    assert client.get("/api/auth/methods").json() == {"sso": False, "password": True}
    assert client.get("/api/auth/login/sso").status_code == 404
    assert client.get("/api/auth/callback").status_code == 404


def test_password_login_can_be_turned_off(client, monkeypatch):
    monkeypatch.setenv("PASSWORD_LOGIN_ENABLED", "false")
    get_settings.cache_clear()
    assert client.post("/api/auth/login", json={"username": "admin", "password": "pw"}).status_code == 403
    assert client.get("/api/auth/methods").json()["password"] is False
    get_settings.cache_clear()


PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 100


@pytest.fixture()
def pictures(monkeypatch):
    """The URLs the app downloads, and what each download returns."""
    asked: list[str] = []
    found: dict = {"value": (PNG, "image/png")}

    def download(url):
        asked.append(url)
        if isinstance(found["value"], Exception):
            raise found["value"]
        return found["value"]

    monkeypatch.setattr(avatars, "download", download)
    return asked, found


@pytest.mark.parametrize(
    "claims, url",
    [
        ({"federated_claims": {"connector_id": "github", "user_id": "42"}}, "https://avatars.githubusercontent.com/u/42?s=256"),
        ({"picture": "https://img.example.test/me.png"}, "https://img.example.test/me.png"),
        ({"picture": "http://img.example.test/me.png"}, None),
        ({"federated_claims": {"connector_id": "google", "user_id": "42"}}, None),
        ({"federated_claims": {"connector_id": "github", "user_id": "../x"}}, None),
        ({}, None),
    ],
)
def test_picture_source(client, provider, pictures, claims, url):
    asked, _ = pictures
    provider.claims = claims
    assert sign_in(client, provider) == "/"
    assert asked == ([url] if url else [])
    me = client.get("/api/auth/me").json()
    assert (me["avatar"] is not None) == bool(url)


def test_picture_is_served_and_kept_when_a_download_fails(client, provider, pictures):
    _, found = pictures
    provider.claims = {"federated_claims": {"connector_id": "github", "user_id": "42"}}
    assert sign_in(client, provider) == "/"
    url = client.get("/api/auth/me").json()["avatar"]
    r = client.get(url)
    assert r.status_code == 200 and r.content == PNG and r.headers["content-type"] == "image/png"
    assert r.headers["x-content-type-options"] == "nosniff"

    found["value"] = httpx.ConnectError("down")
    client.cookies.clear()
    assert sign_in(client, provider) == "/"
    assert client.get("/api/auth/me").json()["avatar"] == url

    profile = client.get("/api/account").json()
    assert profile["avatar"] == url and [i["issuer"] for i in profile["identities"]] == [ISSUER]
    client.cookies.clear()
    assert client.get(url).status_code == 401


def test_no_picture_is_404(authed):
    assert authed.get("/api/auth/me").json()["avatar"] is None
    assert authed.get("/api/account/avatar").status_code == 404
    assert authed.get("/api/account").json()["identities"] == []


def test_scopes_can_be_set(client, provider, monkeypatch):
    monkeypatch.setenv("OIDC_SCOPES", "openid email profile federated:id")
    get_settings.cache_clear()
    query = parse_qs(urlparse(client.get("/api/auth/login/sso").headers["location"]).query)
    assert query["scope"] == ["openid email profile federated:id"]


class _Stream:
    def __init__(self, status, kind, chunks):
        self.status_code, self.headers, self.chunks = status, {"content-type": kind}, chunks

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def iter_bytes(self):
        yield from self.chunks


@pytest.mark.parametrize(
    "url, status, kind, chunks, ok",
    [
        ("https://a.test/p", 200, "image/png", [PNG], True),
        ("https://a.test/p", 200, "image/jpeg; charset=x", [b"x"], True),
        ("https://a.test/p", 200, "image/svg+xml", [b"<svg/>"], False),
        ("https://a.test/p", 200, "text/html", [b"<html>"], False),
        ("https://a.test/p", 302, "image/png", [PNG], False),
        ("https://a.test/p", 200, "image/png", [b"x" * avatars.MAX_BYTES, b"x"], False),
        ("http://a.test/p", 200, "image/png", [PNG], False),
    ],
)
def test_download_limits(monkeypatch, url, status, kind, chunks, ok):
    monkeypatch.setattr(avatars.httpx, "stream", lambda *a, **k: _Stream(status, kind, chunks))
    assert (avatars.download(url) is not None) == ok
