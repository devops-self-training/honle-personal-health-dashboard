"""OpenID Connect sign-in (authorization code flow with PKCE).

The identity provider proves who someone is. Who may use the app is decided here: only
people an admin invited by email, see app/users.py.
"""

import base64
import hashlib
import secrets
import time
from dataclasses import dataclass
from urllib.parse import urlencode

import httpx
import jwt

from app.config import get_settings

METADATA_TTL_S = 3600
# Pinned: the token's own header must not choose how it is checked.
ALGORITHMS = ["RS256"]
CLOCK_SKEW_S = 60


class OidcError(Exception):
    """The sign-in cannot be trusted or completed."""


@dataclass(frozen=True)
class Identity:
    issuer: str
    subject: str
    email: str | None
    email_verified: bool
    name: str | None
    # Where the profile picture can be downloaded, if the provider tells.
    picture: str | None = None


def _picture(claims: dict) -> str | None:
    """The standard `picture` claim, or else the GitHub avatar of a Dex sign-in through GitHub.

    Dex sends no `picture`. With the scope `federated:id` it does send the GitHub user id, which
    never changes, unlike the GitHub login.
    """
    picture = claims.get("picture")
    if isinstance(picture, str) and picture.startswith("https://"):
        return picture
    federated = claims.get("federated_claims")
    if isinstance(federated, dict) and federated.get("connector_id") == "github":
        github_id = str(federated.get("user_id", ""))
        if github_id.isdigit():
            return f"https://avatars.githubusercontent.com/u/{github_id}?s=256"
    return None


# Discovery document and signing keys, with the time they were read.
_cache: dict[str, tuple[float, dict]] = {}


def enabled() -> bool:
    s = get_settings()
    return bool(s.oidc_issuer and s.oidc_client_id and s.oidc_client_secret)


def redirect_uri() -> str:
    return get_settings().public_base_url.rstrip("/") + "/api/auth/callback"


def _get(url: str, refresh: bool = False) -> dict:
    read_at, data = _cache.get(url, (0.0, {}))
    if refresh or not data or time.time() - read_at > METADATA_TTL_S:
        resp = httpx.get(url, timeout=10)
        resp.raise_for_status()
        data = resp.json()
        _cache[url] = (time.time(), data)
    return data


def _metadata() -> dict:
    issuer = get_settings().oidc_issuer
    data = _get(issuer.rstrip("/") + "/.well-known/openid-configuration")
    if data.get("issuer") != issuer:
        raise OidcError("The identity provider reports a different issuer than OIDC_ISSUER")
    return data


def start() -> tuple[str, dict]:
    """The URL to send the browser to, and the values to keep for the callback."""
    s = get_settings()
    flow = {"state": secrets.token_urlsafe(24), "nonce": secrets.token_urlsafe(24), "verifier": secrets.token_urlsafe(64)}
    challenge = base64.urlsafe_b64encode(hashlib.sha256(flow["verifier"].encode()).digest()).rstrip(b"=").decode()
    query = urlencode(
        {
            "response_type": "code",
            "client_id": s.oidc_client_id,
            "redirect_uri": redirect_uri(),
            "scope": s.oidc_scopes,
            "state": flow["state"],
            "nonce": flow["nonce"],
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        }
    )
    return f"{_metadata()['authorization_endpoint']}?{query}", flow


def _signing_key(token: str) -> jwt.PyJWK:
    kid = jwt.get_unverified_header(token).get("kid")
    # A key that is not known yet can be new, so read the keys once more.
    for refresh in (False, True):
        for key in jwt.PyJWKSet.from_dict(_get(_metadata()["jwks_uri"], refresh)).keys:
            if key.key_id == kid:
                return key
    raise OidcError("The ID token is signed with an unknown key")


def verify(id_token: str, nonce: str) -> Identity:
    s = get_settings()
    try:
        claims = jwt.decode(
            id_token,
            _signing_key(id_token),
            algorithms=ALGORITHMS,
            audience=s.oidc_client_id,
            issuer=s.oidc_issuer,
            leeway=CLOCK_SKEW_S,
            options={"require": ["exp", "iat", "iss", "aud", "sub", "nonce"]},
        )
    except jwt.PyJWTError as exc:
        raise OidcError(f"The ID token is not valid: {exc}") from None
    if not secrets.compare_digest(str(claims["nonce"]).encode(), nonce.encode()):
        raise OidcError("The ID token belongs to another sign-in")
    # `is True`: some providers send the text "false".
    return Identity(claims["iss"], claims["sub"], claims.get("email"), claims.get("email_verified") is True, claims.get("name"), _picture(claims))


def finish(code: str, state: str, flow: dict) -> Identity:
    """Exchange the code from the callback for a verified identity."""
    if not secrets.compare_digest(state.encode(), flow["state"].encode()):
        raise OidcError("The sign-in state does not match")
    s = get_settings()
    resp = httpx.post(
        _metadata()["token_endpoint"],
        data={"grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri(), "code_verifier": flow["verifier"]},
        auth=(s.oidc_client_id, s.oidc_client_secret),
        timeout=15,
    )
    if resp.status_code != 200:
        raise OidcError(f"The identity provider refused the code (error {resp.status_code})")
    id_token = resp.json().get("id_token")
    if not id_token:
        raise OidcError("The identity provider sent no ID token")
    return verify(id_token, flow["nonce"])
