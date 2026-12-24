import { useState } from "react";
import { api } from "../lib/api";
import { useMe } from "../lib/me";
import { useAction } from "../lib/useAction";
import { useApi } from "../lib/useApi";
import type { AiStatus } from "../lib/useAi";
import { Card, State } from "./Card";
import { Note } from "./Note";

/** Consent for reviews that send health data to Cloudflare. Hidden when the server has no Workers AI. */
export function AiReviewsCard() {
  const { data: ai, error, reload } = useApi<AiStatus>("/api/claude/ai");
  const { busy, message, run } = useAction();
  if (!error && !ai?.available) return null;

  const save = (on: boolean) =>
    run(() => api("/api/account", { method: "PUT", body: JSON.stringify({ ai_reviews_enabled: on }) }), on ? "AI reviews are on." : "AI reviews are off.").then(reload);

  return (
    <Card title="AI reviews">
      <State error={error} onRetry={reload} />
      {ai && (
        <label className="inline">
          <input type="checkbox" checked={ai.enabled} disabled={busy} onChange={(e) => save(e.target.checked)} />
          <span>Let me ask Cloudflare Workers AI for reviews</span>
        </label>
      )}
      <p className="muted small">
        When you ask for a review, your activity, sleep and health data for that period is sent to Cloudflare. Nothing is sent until you press a review button.
      </p>
      <Note message={message} />
    </Card>
  );
}

export function AccountCard() {
  const me = useMe();
  const [email, setEmail] = useState("");
  const { busy, message, run } = useAction();

  async function remove() {
    if (!window.confirm("Delete your account and all your data? This cannot be undone.")) return;
    const ok = await run(() => api("/api/account/delete", { method: "POST", body: JSON.stringify({ email }) }), "Account deleted.");
    if (ok) window.dispatchEvent(new Event("auth:logout"));
  }

  return (
    <Card title="Account">
      <p>
        Signed in as <b>{me.email}</b>
        {me.role === "admin" && <span className="muted"> · admin</span>}
      </p>
      <details>
        <summary className="muted small">Delete my account</summary>
        <p className="small">
          This permanently deletes your account, Garmin key, activities, health data, journal and reviews. Backups keep a copy until they expire. Type your
          email to confirm.
        </p>
        <div className="btn-row">
          <input type="email" aria-label="Your email" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="off" />
          <button className="danger" disabled={busy || email.trim().toLowerCase() !== me.email} onClick={remove}>
            Delete account and data
          </button>
        </div>
        <Note message={message} />
      </details>
    </Card>
  );
}
