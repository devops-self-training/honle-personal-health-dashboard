"""Protections for every request: no cross-site writes, safe response headers, no secrets in logs."""

import logging
import re
from urllib.parse import urlsplit

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.config import get_settings

UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
# Called by servers with a secret in the path, never by a browser with the session cookie.
NO_BROWSER_PATHS = ("/mcp/", "/garmin/push/")
# The page that documents the API loads its scripts and styles from a CDN.
DOCS_PATHS = ("/api/docs", "/api/openapi.json")
HEADERS = {
    b"x-content-type-options": b"nosniff",
    b"x-frame-options": b"DENY",
    b"referrer-policy": b"no-referrer",
}
API_CSP = b"default-src 'none'; frame-ancestors 'none'"
DOCS_CSP = b"frame-ancestors 'none'"

# Path segments that are secrets: the connector token and the webhook secret.
_SECRET_IN_PATH = re.compile(r"(/mcp/|/garmin/push/)[^/\s?\"]+")
WEAK_SECRET_KEYS = {"", "change-me"}
MIN_SECRET_KEY_LENGTH = 32


def _header(scope: Scope, name: bytes) -> str | None:
    for key, value in scope.get("headers", []):
        if key == name:
            return value.decode("latin-1")
    return None


def is_cross_site(scope: Scope) -> bool:
    """A write the browser sends for another site, including another subdomain of the same domain."""
    fetch_site = _header(scope, b"sec-fetch-site")
    if fetch_site is not None:
        return fetch_site in ("cross-site", "same-site")
    # Older browsers send no Sec-Fetch-Site; compare Origin with the host that was asked.
    origin = _header(scope, b"origin")
    if origin is None:
        return False
    return origin == "null" or urlsplit(origin).netloc != (_header(scope, b"host") or "")


class SecurityMiddleware:
    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        path = scope["path"]
        if scope["method"] in UNSAFE_METHODS and not path.startswith(NO_BROWSER_PATHS) and is_cross_site(scope):
            await send({"type": "http.response.start", "status": 403, "headers": [(b"content-type", b"application/json")]})
            await send({"type": "http.response.body", "body": b'{"detail":"Cross-site request refused"}'})
            return
        csp = DOCS_CSP if path.startswith(DOCS_PATHS) else API_CSP

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                present = {k.lower() for k, _ in headers}
                for key, value in {**HEADERS, b"content-security-policy": csp}.items():
                    if key not in present:
                        headers.append((key, value))
                message = {**message, "headers": headers}
            await send(message)

        await self.app(scope, receive, send_with_headers)


class RedactSecrets(logging.Filter):
    """Keeps connector tokens and the webhook secret out of the access log."""

    def filter(self, record: logging.LogRecord) -> bool:
        if record.args:
            record.args = tuple(_SECRET_IN_PATH.sub(r"\1***", a) if isinstance(a, str) else a for a in record.args)
        return True


def install_log_filter() -> None:
    logging.getLogger("uvicorn.access").addFilter(RedactSecrets())


def check_secret_key() -> None:
    """Whoever knows the key can sign a session cookie for any user."""
    key = get_settings().secret_key
    if key in WEAK_SECRET_KEYS or len(key) < MIN_SECRET_KEY_LENGTH:
        raise RuntimeError(f"SECRET_KEY must be a random value of at least {MIN_SECRET_KEY_LENGTH} characters. Generate one with `python -m app.genkeys`.")
