"""MCP server, so claude.ai (with your own Claude login) can review your data.

Add it in claude.ai: Settings -> Connectors -> Add custom connector, with the
URL that this app's Settings page creates:  https://<domain>/mcp/<token>/

Access control is the unguessable token in the URL. Each user has their own, and
it only opens that user's data. Anyone with the URL can read it, so keep it
private and create a new one in Settings if it leaks. All tools are read-only except
save_activity_review, which only adds a review note to an activity.
"""

from collections.abc import Callable
from contextvars import ContextVar
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations
from starlette.concurrency import run_in_threadpool
from starlette.responses import PlainTextResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from app import claude_data
from app.db import system_session, user_session
from app.users import user_id_for_mcp_token

READ_ONLY = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)

mcp = MCPServer(
    name="garmin-dashboard",
    title="My Garmin data",
    instructions=(
        "Read-only access to the user's own Garmin data: activities with splits and heart-rate zones, "
        "daily health (steps, resting HR, stress, Body Battery), sleep, HRV, weight and VO2 max. "
        "For a workout review call list_activities then get_activity. For a health or sleep review call get_overview. "
        "Use the numbers, say when data is missing, and do not give medical diagnoses. "
        "If the user asks to save a review, call save_activity_review with the activity id and the review text."
    ),
)


# Set for each request from the token in its URL. Without it `_with_db` fails with LookupError.
_current_user: ContextVar[int] = ContextVar("mcp_user_id")


class TokenAuth:
    """ASGI app for /mcp: finds the user of /mcp/<token>/ and passes the request on as that user."""

    def __init__(self):
        # The MCP session manager can run only once per instance, so each app start sets a fresh one.
        self.app: ASGIApp | None = None

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if self.app is None:
            raise RuntimeError("MCP app not started")
        prefix = scope.get("root_path", "")
        token, _, _ = scope["path"].removeprefix(prefix).lstrip("/").partition("/")
        user_id = await run_in_threadpool(_user_id, token) if token else None
        if user_id is None:
            await PlainTextResponse("Not Found", status_code=404)(scope, receive, send)
            return
        reset = _current_user.set(user_id)
        try:
            await self.app({**scope, "root_path": f"{prefix}/{token}"}, receive, send)
        finally:
            _current_user.reset(reset)


def _user_id(token: str) -> int | None:
    with system_session() as db:
        return user_id_for_mcp_token(db, token)


def _with_db(fn: Callable[..., Any], *args, **kwargs) -> Any:
    with user_session(_current_user.get()) as db:
        return fn(db, *args, **kwargs)


def _clamp(days: int, hi: int = 365) -> int:
    return max(1, min(int(days), hi))


@mcp.tool(annotations=READ_ONLY)
def list_activities(days: int = 30, activity_type: str | None = None, limit: int = 30) -> list[dict]:
    """List recent workouts, newest first: id, type, date, distance, duration, pace, heart rate, training effect.

    days: how far back to look (1-365). activity_type: e.g. "running", "cycling" (optional). limit: max rows (1-100).
    """
    return _with_db(claude_data.list_activities, _clamp(days), activity_type, max(1, min(limit, 100)))


@mcp.tool(annotations=READ_ONLY)
def get_activity(activity_id: int) -> dict:
    """Full review data for one workout: summary, per-km splits, time in heart-rate zones, HR drift,
    readiness that day (sleep, HRV, resting HR) and previous sessions of the same type for comparison."""
    result = _with_db(claude_data.activity_detail, activity_id)
    if result is None:
        raise ValueError(f"No activity with id {activity_id}")
    return result


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False))
def save_activity_review(activity_id: int, review: str) -> dict:
    """Save a written review of one workout into the user's dashboard, shown on that activity's page.

    Only call this when the user asks to save or store the review. `review` is Markdown, max 20000 characters.
    """
    def _save(db):
        r = claude_data.save_review(db, activity_id, review, "claude")
        return {"saved": True, "review_id": r.id, "activity_id": activity_id}

    return _with_db(_save)


@mcp.tool(annotations=READ_ONLY)
def get_overview(days: int = 30) -> dict:
    """Health and training overview for the last N days (1-365): averages, first-half vs second-half trend,
    training by type, training load (last 7 days vs the usual week), the app's rule-based sleep flags, daily rows (sleep, HRV, resting HR, stress,
    Body Battery, steps), activities and body metrics."""
    return _with_db(claude_data.overview, _clamp(days))


@mcp.tool(annotations=READ_ONLY)
def get_daily_health(days: int = 30) -> list[dict]:
    """One row per day for the last N days (1-365): steps, resting HR, stress, Body Battery, intensity minutes,
    sleep hours/score/deep%/REM%/bedtime, HRV, HRV status and the user's journal tags for the day."""
    return _with_db(claude_data.daily_rows, _clamp(days))


@mcp.tool(annotations=READ_ONLY)
def get_body_metrics(days: int = 365) -> dict:
    """Weight and body-fat measurements, VO2 max history and latest fitness age for the last N days (1-1825)."""
    return _with_db(claude_data.body_metrics, _clamp(days, 1825))
