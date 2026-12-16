import { useState } from "react";
import { api } from "../lib/api";
import { fmt } from "../lib/format";
import { useApi } from "../lib/useApi";
import { Card, State } from "./Card";

type Review = { id: number; text: string; source: "pasted" | "claude"; created_at: string };

/** Saved reviews for one activity: paste Claude's answer here, or let Claude save it via the connector. */
export function ActivityReviews({ activityId }: { activityId: number }) {
  const { data, error, reload } = useApi<Review[]>(`/api/claude/activity/${activityId}/reviews`);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);

  async function save() {
    setBusy(true);
    setMsg(null);
    try {
      await api(`/api/claude/activity/${activityId}/reviews`, { method: "POST", body: JSON.stringify({ text }) });
      setText("");
      reload();
    } catch (e) {
      setMsg((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function remove(id: number) {
    if (!window.confirm("Delete this review?")) return;
    await api(`/api/claude/reviews/${id}`, { method: "DELETE" }).catch((e: Error) => setMsg(e.message));
    reload();
  }

  return (
    <Card title="Reviews">
      <State error={error} />
      {data?.map((r) => (
        <article key={r.id} className="review">
          <header className="muted small">
            {fmt.dateTime(r.created_at + "Z")} · {r.source === "claude" ? "saved by Claude" : "pasted"}
            <button className="link danger small" onClick={() => remove(r.id)}>
              Delete
            </button>
          </header>
          <div className="review-text">{r.text}</div>
        </article>
      ))}
      <textarea
        className="token"
        rows={4}
        placeholder="Paste Claude's review here (or any notes about this workout)…"
        value={text}
        onChange={(e) => setText(e.target.value)}
      />
      <div className="btn-row">
        <button className="primary" disabled={busy || !text.trim()} onClick={save}>
          {busy ? "Saving…" : "Save review"}
        </button>
        {msg && <span className="state error small">{msg}</span>}
      </div>
    </Card>
  );
}
