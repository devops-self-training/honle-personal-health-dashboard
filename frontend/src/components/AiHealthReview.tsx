import { useState } from "react";
import { api } from "../lib/api";
import { fmt } from "../lib/format";
import { useAi } from "../lib/useAi";
import { useApi } from "../lib/useApi";
import { Markdown } from "./Markdown";
import { Card, State } from "./Card";

type Kind = "health" | "sleep";
type Review = { id: number; kind: Kind; days: number; model: string | null; source: string; text: string; created_at: string };
type Memory = { kind: Kind; notes: string; memory: string; updated_at: string | null };

/** What the next review starts from: the user's own notes and the memory the model keeps between reviews. */
function MemoryProfile({ kind, version }: { kind: Kind; version: number }) {
  const { data, reload } = useApi<Memory>(`/api/claude/memory?kind=${kind}&v=${version}`);
  const [notes, setNotes] = useState<string | null>(null);
  const [memory, setMemory] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  if (!data) return null;

  const notesValue = notes ?? data.notes;
  const memoryValue = memory ?? data.memory;
  const dirty = notesValue !== data.notes || memoryValue !== data.memory;

  async function send(init: RequestInit, done: string) {
    setBusy(true);
    setMsg(null);
    try {
      await api(`/api/claude/memory?kind=${kind}`, init);
      setNotes(null);
      setMemory(null);
      reload();
      setMsg(done);
    } catch (e) {
      setMsg((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  const save = () => send({ method: "PUT", body: JSON.stringify({ notes: notesValue, memory: memoryValue }) }, "Saved.");
  const forget = () => {
    if (window.confirm("Forget your notes and the AI memory for these reviews? Saved reviews are kept.")) send({ method: "DELETE" }, "Memory cleared.");
  };

  return (
    <details className="review-history memory-profile">
      <summary className="muted small">Memory profile{data.memory ? "" : " (empty)"}</summary>
      <p className="muted small">The next review gets these notes, this memory and the latest review, so it can compare with earlier advice.</p>
      <label>
        <span className="small">Your notes (goals, habits, anything the AI should know)</span>
        <textarea rows={3} maxLength={2000} value={notesValue} onChange={(e) => setNotes(e.target.value)} placeholder="e.g. I work night shifts on Mondays; goal: 7.5 h sleep." />
      </label>
      <label>
        <span className="small">AI memory (updated after each review{data.updated_at ? `, last ${fmt.dateTime(data.updated_at + "Z")}` : ""})</span>
        <textarea rows={6} maxLength={2000} value={memoryValue} onChange={(e) => setMemory(e.target.value)} placeholder="Filled in after the first review." />
      </label>
      <div className="btn-row">
        <button disabled={busy || !dirty} onClick={save}>
          Save
        </button>
        <button className="link danger small" disabled={busy || (!data.notes && !data.memory)} onClick={forget}>
          Forget
        </button>
        {msg && <span className="muted small">{msg}</span>}
      </div>
    </details>
  );
}

/** Workers AI review of health, sleep and training for the selected range, with saved earlier reviews. */
export function AiHealthReview({ days, kind = "health", title = "Health review (Workers AI)" }: { days: number; kind?: Kind; title?: string }) {
  const ai = useAi();
  const { data: reviews, error, reload } = useApi<Review[]>(`/api/claude/overview/reviews?kind=${kind}`);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [version, setVersion] = useState(0);
  if (!ai.enabled && !reviews?.length && !error) return null;

  const reviewDays = Math.min(365, Math.max(7, days));
  const [latest, ...older] = reviews ?? [];

  async function run() {
    setBusy(true);
    setErr(null);
    try {
      await api(`/api/claude/overview/ai-review?days=${reviewDays}&kind=${kind}`, { method: "POST" });
      reload();
      setVersion((v) => v + 1);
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
      <State error={error} onRetry={reload} />
      {latest && view(latest)}
      {older.length > 0 && (
        <details className="review-history">
          <summary className="muted small">Earlier reviews ({older.length})</summary>
          {older.map(view)}
        </details>
      )}
      {ai.enabled && <MemoryProfile kind={kind} version={version} />}
      {ai.enabled && (
        <div className="btn-row">
          <button className="primary" disabled={busy} onClick={run}>
            {busy ? `Reviewing with ${ai.model}…` : latest ? `Review last ${reviewDays} days again` : `Review last ${reviewDays} days`}
          </button>
          {busy && <span className="muted small">This can take up to a minute.</span>}
          {err && <span className="state error small" role="alert">{err}</span>}
        </div>
      )}
    </Card>
  );
}
