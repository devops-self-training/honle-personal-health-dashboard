import { useState } from "react";
import { api } from "../lib/api";
import { fmt } from "../lib/format";
import { useAi } from "../lib/useAi";
import { useApi } from "../lib/useApi";
import { Markdown } from "./Markdown";
import { Card } from "./Card";

type Kind = "health" | "sleep";
type Review = { id: number; kind: Kind; days: number; model: string | null; source: string; text: string; created_at: string };

/** Workers AI review of health, sleep and training for the selected range, with saved earlier reviews. */
export function AiHealthReview({ days, kind = "health", title = "Health review (Workers AI)" }: { days: number; kind?: Kind; title?: string }) {
  const ai = useAi();
  const { data: reviews, reload } = useApi<Review[]>(`/api/claude/overview/reviews?kind=${kind}`);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  if (!ai.enabled && !reviews?.length) return null;

  const reviewDays = Math.min(365, Math.max(7, days));
  const [latest, ...older] = reviews ?? [];

  async function run() {
    setBusy(true);
    setErr(null);
    try {
      await api(`/api/claude/overview/ai-review?days=${reviewDays}&kind=${kind}`, { method: "POST" });
      reload();
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function remove(id: number) {
    if (!window.confirm("Delete this review?")) return;
    await api(`/api/claude/overview/reviews/${id}`, { method: "DELETE" }).catch((e: Error) => setErr(e.message));
    reload();
  }

  const view = (r: Review) => (
    <article key={r.id} className="review">
      <header className="muted small">
        {fmt.dateTime(r.created_at + "Z")} · last {r.days} days{r.model ? ` · ${r.model}` : ""} · not medical advice
        <button className="link danger small" onClick={() => remove(r.id)}>
          Delete
        </button>
      </header>
      <div className="review-text">
        <Markdown text={r.text} />
      </div>
    </article>
  );

  return (
    <Card title={title}>
      {latest && view(latest)}
      {older.length > 0 && (
        <details className="review-history">
          <summary className="muted small">Earlier reviews ({older.length})</summary>
          {older.map(view)}
        </details>
      )}
      {ai.enabled && (
        <div className="btn-row">
          <button className="primary" disabled={busy} onClick={run}>
            {busy ? `Reviewing with ${ai.model}…` : latest ? `Review last ${reviewDays} days again` : `Review last ${reviewDays} days`}
          </button>
          {busy && <span className="muted small">This can take up to a minute.</span>}
          {err && <span className="state error small">{err}</span>}
        </div>
      )}
    </Card>
  );
}
