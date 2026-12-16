"""Optional LLM reviews through Cloudflare Workers AI (REST API, OpenAI-compatible endpoint).

Off unless CF_ACCOUNT_ID and CF_API_TOKEN are set. Uses the same prompts as "Copy for Claude".
The prompt (workout, sleep and health data) is sent to Cloudflare for inference.
Called only from the backend, so the API token never reaches the browser.
Docs: https://developers.cloudflare.com/workers-ai/configuration/open-ai-compatibility/
"""

import httpx

from app.config import get_settings


class WorkersAIError(RuntimeError):
    pass


API_BASE = "https://api.cloudflare.com/client/v4/accounts"

# Docs: https://developers.cloudflare.com/workers-ai/platform/errors/
_STATUS_HINTS = {
    400: "bad request or unknown model (check CF_AI_MODEL)",
    401: "API token missing or invalid (CF_API_TOKEN)",
    403: "token lacks Workers AI Read and Edit permissions, or the model needs a Workers Paid plan or license agreement",
    404: "account or model not found (check CF_ACCOUNT_ID and CF_AI_MODEL)",
    408: "Workers AI timed out; try again",
    410: "model is deprecated; pick another CF_AI_MODEL",
    413: "prompt too large for this model",
    429: "daily free allocation used up or capacity exceeded; try again later",
}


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
        raise WorkersAIError("Workers AI is not configured (set CF_ACCOUNT_ID and CF_API_TOKEN)")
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
        raise WorkersAIError(f"Could not reach Workers AI: {exc}") from exc
    if r.status_code != 200:
        hint = _STATUS_HINTS.get(r.status_code)
        raise WorkersAIError(f"Workers AI returned {r.status_code}: {hint + ' – ' if hint else ''}{_error_detail(r)[:300]}")
    try:
        choices = r.json().get("choices") or []
        text = ((choices[0].get("message") or {}).get("content") or "").strip() if choices else ""
    except (ValueError, AttributeError) as exc:
        raise WorkersAIError("Workers AI returned an unexpected response") from exc
    if not text:
        raise WorkersAIError("Workers AI returned an empty answer (try raising CF_AI_MAX_TOKENS)")
    return text
