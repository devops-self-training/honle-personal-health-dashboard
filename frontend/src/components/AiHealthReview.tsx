import { useState } from "react";
import { api } from "../lib/api";
import { useAi } from "../lib/useAi";
import { Card } from "./Card";

type Result = { text: string; model: string; days: number };

/** Asks Workers AI to review health, sleep and training for the selected range. */
export function AiHealthReview({ days, title = "Health review (Workers AI)" }: { days: number; title?: string }) {
  const ai = useAi();
  const [result, setResult] = useState<Result | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  if (!ai.enabled) return null;

  const reviewDays = Math.min(365, Math.max(7, days));

  async function run() {
    setBusy(true);
    setErr(null);
    try {
      setResult(await api<Result>(`/api/claude/overview/ai-review?days=${reviewDays}`, { method: "POST" }));
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card title={title}>
      {result && (
        <article className="review">
          <header className="muted small">
            {result.model} · last {result.days} days · not medical advice
          </header>
          <div className="review-text">{result.text}</div>
        </article>
      )}
      <div className="btn-row">
        <button className="primary" disabled={busy} onClick={run}>
          {busy ? `Reviewing with ${ai.model}…` : result ? "Review again" : `Review last ${reviewDays} days`}
        </button>
        {busy && <span className="muted small">This can take up to a minute.</span>}
        {err && <span className="state error small">{err}</span>}
      </div>
    </Card>
  );
}
