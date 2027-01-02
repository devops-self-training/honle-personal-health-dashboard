import { useRef, useState } from "react";
import { Card, State } from "../components/Card";
import { Note, type Message } from "../components/Note";
import { api } from "../lib/api";
import { fmt, isoDaysAgo, shiftDay } from "../lib/format";
import { t, type MessageKey } from "../lib/i18n";
import type { JournalEntry, TagEffect } from "../lib/types";
import { useApi } from "../lib/useApi";
import { useQuery } from "../lib/useQuery";
import { useTitle } from "../lib/useTitle";

const TAGS: [string, MessageKey][] = [
  ["alcohol", "dashboard.journal.tag.alcohol"],
  ["late_caffeine", "dashboard.journal.tag.lateCaffeine"],
  ["late_meal", "dashboard.journal.tag.lateMeal"],
  ["stress", "dashboard.journal.tag.stress"],
  ["illness", "dashboard.journal.tag.illness"],
  ["travel", "dashboard.journal.tag.travel"],
];
const TAG_KEY: Record<string, MessageKey> = Object.fromEntries(TAGS);
/** The display name of a tag; an unknown tag shows as stored. */
const tagName = (tag: string) => (TAG_KEY[tag] ? t(TAG_KEY[tag]) : tag);
const RECENT_DAYS = 30;

const METRICS: Record<TagEffect["metrics"][number]["metric"], [MessageKey, (v: number) => string]> = {
  sleep_score: ["dashboard.metric.sleepScore", (v) => fmt.int(v)],
  sleep_h: ["dashboard.metric.sleep", (v) => fmt.duration(v * 3600)],
  hrv: ["dashboard.metric.hrv", (v) => `${fmt.int(v)} ms`],
  resting_hr: ["dashboard.metric.restingHr", (v) => `${fmt.int(v)} bpm`],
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
    send(() => api(`/api/journal/${day}`, { method: "PUT", body: JSON.stringify({ tags, note: text }) }), t("dashboard.journal.saved"));
  }

  function send(request: () => Promise<unknown>, done: string) {
    setMsg(null);
    queue.current = queue.current.then(request).then(
      () => {
        setMsg({ text: done });
        onSaved();
      },
      (e: Error) => setMsg({ text: t("dashboard.journal.notSaved", { error: e.message }), error: true }),
    );
  }

  function toggle(tag: string) {
    const now = wanted.current?.tags ?? [];
    put(now.includes(tag) ? now.filter((x) => x !== tag) : [...now, tag], wanted.current?.note ?? "");
  }

  function clear() {
    wanted.current = null;
    setSaved(null);
    setNote("");
    send(() => api(`/api/journal/${day}`, { method: "DELETE" }), t("dashboard.journal.removed"));
  }

  return (
    <>
      <div className="tags" role="group" aria-label={t("dashboard.journal.whatHappened")}>
        {TAGS.map(([tag, label]) => {
          const on = !!saved?.tags.includes(tag);
          return (
            <button key={tag} className={on ? "tag on" : "tag"} aria-pressed={on} onClick={() => toggle(tag)}>
              {t(label)}
            </button>
          );
        })}
        <button className={saved && !saved.tags.length ? "tag on" : "tag"} aria-pressed={!!saved && !saved.tags.length} onClick={() => put([], wanted.current?.note ?? "")}>
          {t("dashboard.journal.nothingSpecial")}
        </button>
      </div>
      <label className="journal-note">
        {t("dashboard.journal.note")} <span className="muted small">{t("dashboard.journal.noteHint")}</span>
        <textarea rows={2} maxLength={2000} value={note} onChange={(e) => setNote(e.target.value)} />
      </label>
      <div className="btn-row">
        <button disabled={note.trim() === (saved?.note ?? "")} onClick={() => put(wanted.current?.tags ?? [], note.trim())}>
          {t("dashboard.journal.saveNote")}
        </button>
        {saved && (
          <button className="link danger" onClick={clear}>
            {t("dashboard.journal.removeEntry")}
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
    <Card title={t("dashboard.journal.nightAfter")}>
      <State {...state} />
      {effects && !ready.length && (
        <p className="state">{t("dashboard.journal.nothingToCompare")}</p>
      )}
      {ready.map((e) => (
        <div key={e.tag} className="effect scroll-x">
          <h3>{tagName(e.tag)}</h3>
          <table className="table">
            <thead>
              <tr>
                <th>{t("dashboard.journal.average")}</th>
                <th className="num">{t("dashboard.journal.with")}</th>
                <th className="num">{t("dashboard.journal.without")}</th>
                <th className="num">{t("dashboard.journal.nights")}</th>
              </tr>
            </thead>
            <tbody>
              {e.metrics.map((m) => {
                const [name, show] = METRICS[m.metric];
                return (
                  <tr key={m.metric}>
                    <td>{t(name)}</td>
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
      {waiting.length > 0 && <p className="muted small">{t("dashboard.journal.notEnough", { list: waiting.map((e) => `${tagName(e.tag)} (${e.days})`).join(", ") })}</p>}
      {ready.length > 0 && <p className="muted small">{t("dashboard.journal.caveat")}</p>}
    </Card>
  );
}

export function Journal() {
  useTitle(t("dashboard.nav.journal"));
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
        <h1>{t("dashboard.nav.journal")}</h1>
        <div className="controls">
          <button onClick={() => go(shiftDay(day, -1))} aria-label={t("dashboard.journal.prevDay")}>
            ←
          </button>
          <input type="date" aria-label={t("dashboard.journal.day")} value={day} max={today} onChange={(e) => go(e.target.value)} />
          <button onClick={() => go(shiftDay(day, 1))} aria-label={t("dashboard.journal.nextDay")} disabled={day === today}>
            →
          </button>
        </div>
      </div>
      <Card title={day === today ? t("dashboard.cal.today") : fmt.date(day)}>
        <p className="muted small">{t("dashboard.journal.intro")}</p>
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
        <Card title={t("dashboard.journal.lastDays", { n: RECENT_DAYS })}>
          <State {...recent.state} refreshing={false} />
          {recent.data?.length === 0 && <p className="state">{t("dashboard.journal.noEntries")}</p>}
          {!!recent.data?.length && (
            <ul className="journal-list">
              {recent.data.map((e) => (
                <li key={e.day}>
                  <button className="link" onClick={() => go(e.day)}>
                    {fmt.date(e.day)}
                  </button>
                  <div>
                    {e.tags.map(tagName).join(", ") || <span className="muted">{t("dashboard.journal.nothingSpecial")}</span>}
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
