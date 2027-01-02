"""Optional LLM reviews through Cloudflare Workers AI (REST API, OpenAI-compatible endpoint).

Off unless CF_ACCOUNT_ID and CF_API_TOKEN are set. Uses the same prompts as "Copy for Claude".
The prompt (workout, sleep and health data) is sent to Cloudflare for inference.
Called only from the backend, so the API token never reaches the browser.
Docs: https://developers.cloudflare.com/workers-ai/configuration/open-ai-compatibility/
"""

import httpx

from app.config import get_settings
from app.i18n import tr


class WorkersAIError(RuntimeError):
    pass


API_BASE = "https://api.cloudflare.com/client/v4/accounts"

# Docs: https://developers.cloudflare.com/workers-ai/platform/errors/
# Text in app/locales, under "ai.hint.<status>".
_STATUS_HINTS = {400, 401, 403, 404, 408, 410, 413, 429}


def enabled() -> bool:
    s = get_settings()
    return bool(s.cf_account_id and s.cf_api_token)


def _error_detail(r: httpx.Response) -> str:
    try:
        body = r.json()
    except ValueError:
        return r.text
    errors = body.get("errors") if isinstance(body, dict) else None
    if errors:
        return "; ".join(str(e.get("message", e)) if isinstance(e, dict) else str(e) for e in errors)
    err = body.get("error") if isinstance(body, dict) else None
    if isinstance(err, dict):
        return str(err.get("message", err))
    return str(err or body)


def chat(prompt: str) -> str:
    """Send one user prompt and return the model's full answer."""
    s = get_settings()
    if not enabled():
        raise WorkersAIError(tr("ai.not_configured"))
    try:
        r = httpx.post(
            f"{API_BASE}/{s.cf_account_id}/ai/v1/chat/completions",
            headers={"Authorization": f"Bearer {s.cf_api_token}"},
            json={
                "model": s.cf_ai_model,
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.3,
                "max_completion_tokens": s.cf_ai_max_tokens,
            },
            timeout=s.cf_ai_timeout_s,
        )
    except httpx.HTTPError as exc:
        raise WorkersAIError(tr("ai.unreachable", error=exc)) from exc
    if r.status_code != 200:
        hint = tr(f"ai.hint.{r.status_code}") + " – " if r.status_code in _STATUS_HINTS else ""
        raise WorkersAIError(tr("ai.status", status=r.status_code, hint=hint, detail=_error_detail(r)[:300]))
    try:
        choices = r.json().get("choices") or []
        text = ((choices[0].get("message") or {}).get("content") or "").strip() if choices else ""
    except (ValueError, AttributeError) as exc:
        raise WorkersAIError(tr("ai.unexpected")) from exc
    if not text:
        raise WorkersAIError(tr("ai.empty"))
    return text
