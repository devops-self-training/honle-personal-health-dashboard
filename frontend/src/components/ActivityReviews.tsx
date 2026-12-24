import { useState } from "react";
import { api } from "../lib/api";
import { fmt } from "../lib/format";
import { useApi } from "../lib/useApi";
import { useAi } from "../lib/useAi";
import { Markdown } from "./Markdown";
import { Card, State } from "./Card";

type Review = { id: number; text: string; source: "pasted" | "claude" | "ollama" | "workers_ai"; created_at: string };

const SOURCE_LABEL: Record<Review["source"], string> = { pasted: "pasted", claude: "saved by Claude", ollama: "local model (Ollama)", workers_ai: "Workers AI" };

/** Saved reviews for one activity: paste Claude's answer here, or let Claude save it via the connector. */
export function ActivityReviews({ activityId }: { activityId: number }) {
  const { data, error, reload } = useApi<Review[]>(`/api/claude/activity/${activityId}/reviews`);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const ai = useAi();
  const [generating, setGenerating] = useState(false);

  async function generate() {
    setGenerating(true);
    setMsg(null);
    try {
      await api(`/api/claude/activity/${activityId}/ai-review`, { method: "POST" });
      reload();
    } catch (e) {
      setMsg((e as Error).message);
    } finally {
      setGenerating(false);
    }
  }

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
      <State error={error} onRetry={reload} />
      {data?.map((r) => (
        <article key={r.id} className="review">
          <header className="muted small">
            {fmt.dateTime(r.created_at + "Z")} · {SOURCE_LABEL[r.source] ?? r.source}
            <button className="link danger small" onClick={() => remove(r.id)}>
              Delete
            </button>
          </header>
          <div className="review-text"><Markdown text={r.text} /></div>
        </article>
      ))}
      <textarea
        className="token"
        aria-label="Your review or notes"
        rows={4}
        placeholder="Paste Claude's review here (or any notes about this workout)…"
        value={text}
        onChange={(e) => setText(e.target.value)}
      />
      <div className="btn-row">
        <button className="primary" disabled={busy || !text.trim()} onClick={save}>
          {busy ? "Saving…" : "Save review"}
        </button>
        {ai.enabled && (
          <button disabled={generating} onClick={generate} title={`Runs ${ai.model} on Cloudflare Workers AI and saves the answer`}>
            {generating ? `Reviewing with ${ai.model}…` : "Review with Workers AI"}
          </button>
        )}
        {msg && <span className="state error small" role="alert">{msg}</span>}
      </div>
    </Card>
  );
}
