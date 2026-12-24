import { useRef, useState } from "react";
import { Card, State } from "../components/Card";
import { Note, type Message } from "../components/Note";
import { api } from "../lib/api";
import { fmt, isoDaysAgo, shiftDay } from "../lib/format";
import type { JournalEntry, TagEffect } from "../lib/types";
import { useApi } from "../lib/useApi";
import { useQuery } from "../lib/useQuery";
import { useTitle } from "../lib/useTitle";

const TAGS: [string, string][] = [
  ["alcohol", "Alcohol"],
  ["late_caffeine", "Late caffeine"],
  ["late_meal", "Late meal"],
  ["stress", "Stress"],
  ["illness", "Illness"],
  ["travel", "Travel"],
];
const TAG_NAME = Object.fromEntries(TAGS);
const RECENT_DAYS = 30;

const METRICS: Record<TagEffect["metrics"][number]["metric"], [string, (v: number) => string]> = {
  sleep_score: ["Sleep score", (v) => fmt.int(v)],
  sleep_h: ["Sleep", (v) => fmt.duration(v * 3600)],
  hrv: ["HRV", (v) => `${fmt.int(v)} ms`],
  resting_hr: ["Resting HR", (v) => `${fmt.int(v)} bpm`],
};

/** Tags save on tap. Mount with a key per day, so nothing carries over between days. */
function DayEditor({ day, entry, onSaved }: { day: string; entry: JournalEntry | null; onSaved: () => void }) {
  const [saved, setSaved] = useState(entry);
  const [note, setNote] = useState(entry?.note ?? "");
  const [msg, setMsg] = useState<Message | null>(null);
  // Latest wanted entry, and one request at a time, so quick taps arrive in order.
  const wanted = useRef(entry);
  const queue = useRef(Promise.resolve());

  function put(tags: string[], text: string) {
    const next = { day, tags, note: text };
    wanted.current = next;
    setSaved(next);
    send(() => api(`/api/journal/${day}`, { method: "PUT", body: JSON.stringify({ tags, note: text }) }), "Saved");
  }

  function send(request: () => Promise<unknown>, done: string) {
    setMsg(null);
    queue.current = queue.current.then(request).then(
      () => {
        setMsg({ text: done });
        onSaved();
      },
      (e: Error) => setMsg({ text: `Not saved. ${e.message}`, error: true }),
    );
  }

  function toggle(tag: string) {
    const now = wanted.current?.tags ?? [];
    put(now.includes(tag) ? now.filter((t) => t !== tag) : [...now, tag], wanted.current?.note ?? "");
  }

  function clear() {
    wanted.current = null;
    setSaved(null);
    setNote("");
    send(() => api(`/api/journal/${day}`, { method: "DELETE" }), "Entry removed");
  }

  return (
    <>
      <div className="tags" role="group" aria-label="What happened this day">
        {TAGS.map(([tag, label]) => {
          const on = !!saved?.tags.includes(tag);
          return (
            <button key={tag} className={on ? "tag on" : "tag"} aria-pressed={on} onClick={() => toggle(tag)}>
              {label}
            </button>
          );
        })}
        <button className={saved && !saved.tags.length ? "tag on" : "tag"} aria-pressed={!!saved && !saved.tags.length} onClick={() => put([], wanted.current?.note ?? "")}>
          Nothing special
        </button>
      </div>
      <label className="journal-note">
        Note <span className="muted small">(only shown here, not sent to AI reviews)</span>
        <textarea rows={2} maxLength={2000} value={note} onChange={(e) => setNote(e.target.value)} />
      </label>
      <div className="btn-row">
        <button disabled={note.trim() === (saved?.note ?? "")} onClick={() => put(wanted.current?.tags ?? [], note.trim())}>
          Save note
        </button>
        {saved && (
          <button className="link danger" onClick={clear}>
            Remove entry
          </button>
        )}
        <Note message={msg} />
      </div>
    </>
  );
}

function EffectsCard({ effects, state }: { effects: TagEffect[] | null; state: Parameters<typeof State>[0] }) {
  const ready = effects?.filter((e) => e.metrics.length) ?? [];
  const waiting = effects?.filter((e) => !e.metrics.length && e.days > 0) ?? [];
  return (
    <Card title="The night after">
      <State {...state} />
      {effects && !ready.length && (
        <p className="state">Nothing to compare yet. A tag needs 3 nights with it and 5 without. Use "Nothing special" on normal days, so they count as nights without.</p>
      )}
      {ready.map((e) => (
        <div key={e.tag} className="effect scroll-x">
          <h3>{TAG_NAME[e.tag]}</h3>
          <table className="table">
            <thead>
              <tr>
                <th>Average</th>
                <th className="num">With</th>
                <th className="num">Without</th>
                <th className="num">Nights</th>
              </tr>
            </thead>
            <tbody>
              {e.metrics.map((m) => {
                const [name, show] = METRICS[m.metric];
                return (
                  <tr key={m.metric}>
                    <td>{name}</td>
                    <td className="num">
                      <strong>{show(m.with_tag)}</strong>
                    </td>
                    <td className="num">{show(m.without)}</td>
                    <td className="num muted">
                      {m.nights_with} / {m.nights_without}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      ))}
      {waiting.length > 0 && <p className="muted small">Not enough nights yet: {waiting.map((e) => `${TAG_NAME[e.tag]} (${e.days})`).join(", ")}.</p>}
      {ready.length > 0 && <p className="muted small">Last 180 days, journal days only. A difference can have other causes, especially with few nights.</p>}
    </Card>
  );
}

export function Journal() {
  useTitle("Journal");
  const { params, update } = useQuery();
  const today = isoDaysAgo(0);
  const wanted = params.get("day") ?? "";
  const day = /^20\d\d-\d\d-\d\d$/.test(wanted) && !isNaN(Date.parse(wanted)) && wanted <= today ? wanted : today;
  const go = (d: string) => d && d <= today && update({ day: d === today ? null : d });

  const entry = useApi<JournalEntry[]>(`/api/journal?from=${day}&to=${day}`);
  const recent = useApi<JournalEntry[]>(`/api/journal?from=${isoDaysAgo(RECENT_DAYS)}&to=${today}`);
  const effects = useApi<TagEffect[]>("/api/journal/effects");

  return (
    <>
      <div className="page-head">
        <h1>Journal</h1>
        <div className="controls">
          <button onClick={() => go(shiftDay(day, -1))} aria-label="Previous day">
            ←
          </button>
          <input type="date" aria-label="Day" value={day} max={today} onChange={(e) => go(e.target.value)} />
          <button onClick={() => go(shiftDay(day, 1))} aria-label="Next day" disabled={day === today}>
            →
          </button>
        </div>
      </div>
      <Card title={day === today ? "Today" : fmt.date(day)}>
        <p className="muted small">Tag what happened during the day. It is compared with the night that follows.</p>
        <State error={entry.error} loading={!entry.fresh && !entry.error} onRetry={entry.reload} />
        {entry.fresh && entry.data && (
          <DayEditor
            key={day}
            day={day}
            entry={entry.data[0] ?? null}
            onSaved={() => {
              recent.reload();
              effects.reload();
            }}
          />
        )}
      </Card>
      <div className="grid-2">
        <EffectsCard effects={effects.data} state={{ ...effects.state, refreshing: false }} />
        <Card title={`Last ${RECENT_DAYS} days`}>
          <State {...recent.state} refreshing={false} />
          {recent.data?.length === 0 && <p className="state">No entries yet.</p>}
          {!!recent.data?.length && (
            <ul className="journal-list">
              {recent.data.map((e) => (
                <li key={e.day}>
                  <button className="link" onClick={() => go(e.day)}>
                    {fmt.date(e.day)}
                  </button>
                  <div>
                    {e.tags.map((t) => TAG_NAME[t] ?? t).join(", ") || <span className="muted">Nothing special</span>}
                    {e.note && <div className="muted small">{e.note}</div>}
                  </div>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>
    </>
  );
}
