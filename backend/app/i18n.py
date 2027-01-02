"""User-facing text in the language the request asks for.

The frontend sends `Accept-Language` on every /api request. `LanguageMiddleware` puts the
chosen language in `current_lang` for the request; `tr()` reads it. Background tasks run
after the request, so routes pass `current_lang.get()` to the task, which wraps its work in
`use_lang()`. English is the default and the fallback for missing keys.
"""

import contextlib
import string
from collections.abc import Iterator
from contextvars import ContextVar

from starlette.types import ASGIApp, Receive, Scope, Send

from app.locales import en, vi

DEFAULT = "en"
CATALOGS: dict[str, dict[str, str]] = {"en": en.MESSAGES, "vi": vi.MESSAGES}

current_lang: ContextVar[str] = ContextVar("current_lang", default=DEFAULT)


class _ViFormatter(string.Formatter):
    """Writes 6.5 as 6,5, as Vietnamese does."""

    def format_field(self, value, format_spec: str) -> str:
        text = super().format_field(value, format_spec)
        return text.replace(".", ",") if isinstance(value, float) else text


_FORMATTERS = {"vi": _ViFormatter()}


def tr(key: str, /, **values) -> str:
    """The text for `key` in the current language, with `values` filled in."""
    text = CATALOGS.get(current_lang.get(), {}).get(key) or CATALOGS[DEFAULT].get(key) or key
    return _FORMATTERS.get(current_lang.get(), string.Formatter()).vformat(text, (), values) if values else text


def parse_accept_language(header: str | None) -> str:
    """The best supported language in an Accept-Language header; English if none match."""
    if not header:
        return DEFAULT
    choices = []
    for i, part in enumerate(header.split(",")):
        tag, _, params = part.strip().partition(";")
        q = 1.0
        for param in params.split(";"):
            name, _, value = param.strip().partition("=")
            if name == "q":
                try:
                    q = float(value)
                except ValueError:
                    q = 0.0
        lang = tag.strip().lower().split("-")[0]
        if lang in CATALOGS and q > 0:
            choices.append((-q, i, lang))
    return min(choices)[2] if choices else DEFAULT


@contextlib.contextmanager
def use_lang(lang: str | None) -> Iterator[None]:
    token = current_lang.set(lang if lang in CATALOGS else DEFAULT)
    try:
        yield
    finally:
        current_lang.reset(token)


class LanguageMiddleware:
    """Sets `current_lang` from the Accept-Language header for each HTTP request.

    MCP requests stay English: the tools there are read by Claude, not shown in the app."""

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["path"].startswith("/mcp"):
            return await self.app(scope, receive, send)
        header = next((v.decode("latin-1") for k, v in scope.get("headers", []) if k == b"accept-language"), None)
        with use_lang(parse_accept_language(header)):
            await self.app(scope, receive, send)
