"""Today's date where the user is, not where the server runs.

The frontend sends `X-UTC-Offset` (minutes east of UTC) on every /api request. `ClockMiddleware`
puts it in `current_offset`; `today()` reads it. Without the header (MCP, webhooks) the server's
own time zone counts. Background tasks get the offset as an argument and wrap their work in
`use_offset()`, as they do with the language.
"""

import contextlib
import re
from collections.abc import Iterator
from contextvars import ContextVar
from datetime import UTC, date, datetime, timedelta

from starlette.types import ASGIApp, Receive, Scope, Send

# Real offsets run from UTC-12 to UTC+14.
MIN_OFFSET, MAX_OFFSET = -12 * 60, 14 * 60

current_offset: ContextVar[int | None] = ContextVar("current_offset", default=None)


def today() -> date:
    offset = current_offset.get()
    if offset is None:
        return date.today()
    return (datetime.now(UTC) + timedelta(minutes=offset)).date()


def parse_offset(header: str | None) -> int | None:
    """The offset in minutes, or None if the header is missing or makes no sense."""
    if not header or not re.fullmatch(r"-?\d{1,3}", header, re.ASCII):
        return None
    offset = int(header)
    return offset if MIN_OFFSET <= offset <= MAX_OFFSET else None


@contextlib.contextmanager
def use_offset(offset: int | None) -> Iterator[None]:
    token = current_offset.set(offset)
    try:
        yield
    finally:
        current_offset.reset(token)


class ClockMiddleware:
    """Sets `current_offset` from the X-UTC-Offset header for each HTTP request."""

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        header = next((v.decode("latin-1") for k, v in scope.get("headers", []) if k == b"x-utc-offset"), None)
        with use_offset(parse_offset(header)):
            await self.app(scope, receive, send)
