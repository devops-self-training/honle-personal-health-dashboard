import { useState } from "react";
import { api } from "../lib/api";
import { fmt } from "../lib/format";
import { t, type MessageKey } from "../lib/i18n";
import { useApi } from "../lib/useApi";
import { useAi } from "../lib/useAi";
import { Markdown } from "./Markdown";
import { Card, State } from "./Card";

type Review = { id: number; text: string; source: "pasted" | "claude" | "ollama" | "workers_ai"; created_at: string };

const SOURCE_LABEL: Record<Review["source"], MessageKey> = {
  pasted: "dashboard.review.source.pasted",
  claude: "dashboard.review.source.claude",
  ollama: "dashboard.review.source.ollama",
  workers_ai: "dashboard.review.source.workersAi",
};

/** Saved reviews for one activity, from Workers AI or saved by Claude through the connector. Hidden when there is nothing to show or do. */
export function ActivityReviews({ activityId }: { activityId: number }) {
  const { data, error, reload } = useApi<Review[]>(`/api/claude/activity/${activityId}/reviews`);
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

  async function remove(id: number) {
    if (!window.confirm(t("dashboard.review.deleteConfirm"))) return;
    await api(`/api/claude/reviews/${id}`, { method: "DELETE" }).catch((e: Error) => setMsg(e.message));
    reload();
  }

  if (!error && !data?.length && !ai.enabled) return null;

  return (
    <Card title={t("dashboard.review.title")}>
      <State error={error} onRetry={reload} />
      {data?.map((r) => (
        <article key={r.id} className="review">
          <header className="muted small">
            {fmt.dateTime(r.created_at + "Z")} · {SOURCE_LABEL[r.source] ? t(SOURCE_LABEL[r.source]) : r.source}
            <button className="link danger small" onClick={() => remove(r.id)}>
              {t("dashboard.review.delete")}
            </button>
          </header>
          <div className="review-text"><Markdown text={r.text} /></div>
        </article>
      ))}
      <div className="btn-row">
        {ai.enabled && (
          <button disabled={generating} onClick={generate} title={t("dashboard.review.workersHint", { model: ai.model ?? "" })}>
            {generating ? t("dashboard.review.reviewing", { model: ai.model ?? "" }) : t("dashboard.review.withWorkers")}
          </button>
        )}
        {msg && <span className="state error small" role="alert">{msg}</span>}
      </div>
    </Card>
  );
}
