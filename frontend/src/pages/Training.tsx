import { useState, type FormEvent } from "react";
import { Link } from "react-router";
import { Card, State } from "../components/Card";
import { Note, type Message } from "../components/Note";
import { RangePicker } from "../components/RangePicker";
import { StatTile } from "../components/StatTile";
import { TrendLine } from "../components/charts/TrendLine";
import { api } from "../lib/api";
import { locale, t, type MessageKey } from "../lib/i18n";
import { fmt, isoDaysAgo, parseTime } from "../lib/format";
import { DASHBOARD_RANGES, isRange } from "../lib/ranges";
import type { Goal, RecordRow, TrainingLoad } from "../lib/types";
import { useApi } from "../lib/useApi";
import { useQuery } from "../lib/useQuery";
import { useTitle } from "../lib/useTitle";

const RECORD_KM = [1, 5, 10];
const FROM_HERE = { from: "/training" };

const STATUS: Record<NonNullable<TrainingLoad["status"]>, [MessageKey, MessageKey]> = {
  low: ["training.status.low", "training.status.lowText"],
  steady: ["training.status.steady", "training.status.steadyText"],
  rising: ["training.status.rising", "training.status.risingText"],
  high: ["training.status.high", "training.status.highText"],
};

function LoadCard({ days, onDays }: { days: number; onDays: (d: number) => void }) {
  const { data, state } = useApi<TrainingLoad>(`/api/training/load?days=${days}`);
  const status = data?.status ? STATUS[data.status] : null;
  const none = !!data && !data.trend.some((w) => w.week > 0);
  return (
    <Card title={t("training.load.title")} actions={<RangePicker days={days} ranges={DASHBOARD_RANGES} onChange={onDays} />}>
      <State {...state} empty={none} />
      {data && !none && (
        <>
          <div className="tiles">
            <StatTile label={t("training.load.last7")} value={fmt.int(data.week)} sub={t("training.load.to", { date: fmt.date(data.as_of) })} />
            <StatTile label={t("training.load.usualWeek")} value={fmt.int(data.usual_week)} sub={t("training.load.avg28")} />
            <StatTile label={t("training.load.compared")} value={data.ratio != null ? `${Math.round(data.ratio * 100)}%` : "–"} sub={t("training.load.ofUsual")} />
          </div>
          <p className="load-status">
            {status ? (
              <>
                <strong>{t(status[0])}.</strong> {t(status[1])}
              </>
            ) : (
              t("training.load.needsHistory")
            )}
          </p>
          <TrendLine
            rows={data.trend}
            x="day"
            series={[
              { name: t("training.load.last7"), key: "week" },
              { name: t("training.load.usualWeek"), key: "usual_week" },
            ]}
          />
          <p className="muted small">
            {t("training.load.explainBefore")}<Link to="/settings">{t("training.load.settings")}</Link>{t("training.load.explainAfter")}
            {data.activities_without_hr > 0 && t(data.activities_without_hr === 1 ? "training.load.noHr.one" : "training.load.noHr.other", { count: data.activities_without_hr })}
          </p>
        </>
      )}
    </Card>
  );
}

const km = (m: number) => `${(m / 1000).toLocaleString(locale(), { maximumFractionDigits: 2 })} km`;

/** What is still missing for a goal, or null when it is reached or there is no run to compare. */
function goalGap(goal: Goal): string | null {
  if (goal.best == null || goal.status === "achieved") return null;
  if (goal.kind === "run_time") return t("training.goal.toGain", { time: fmt.time(goal.best - goal.target_s!) });
  return t("training.goal.toGo", { distance: km(goal.distance_m - goal.best) });
}

function goalStatus(goal: Goal): string {
  if (goal.status === "achieved") return t("training.goal.achieved");
  if (goal.status === "missed") return t("training.goal.missed");
  if (goal.days_left === 0) return t("training.goal.lastDay");
  return t(goal.days_left === 1 ? "training.goal.daysLeft.one" : "training.goal.daysLeft.other", { count: goal.days_left });
}

function goalBest(goal: Goal): string {
  if (goal.best == null) return t("training.goal.noRun");
  return t("training.goal.bestSoFar", { value: goal.kind === "run_time" ? fmt.time(goal.best) : km(goal.best) });
}

function GoalItem({ goal, onRemove }: { goal: Goal; onRemove: () => void }) {
  const title = goal.kind === "run_time" ? t("training.goal.runTimeTitle", { distance: km(goal.distance_m), time: fmt.time(goal.target_s) }) : t("training.goal.runDistanceTitle", { distance: km(goal.distance_m) });
  const best = goalBest(goal);
  const gap = goalGap(goal);
  return (
    <li className="goal">
      <div>
        <strong>{title}</strong> <span className="muted">{t("training.goal.by", { date: fmt.date(goal.deadline) })}</span>
        <div className="small">
          {goal.best_activity_id != null ? <Link to={`/activities/${goal.best_activity_id}`} state={FROM_HERE}>{best}</Link> : <span className="muted">{best}</span>}
          {gap && <span className="muted"> · {gap}</span>}
        </div>
      </div>
      <span className={`goal-status ${goal.status}`}>{goalStatus(goal)}</span>
      <button className="link danger" onClick={onRemove} aria-label={t("training.goal.removeAria", { title })}>
        {t("training.goal.remove")}
      </button>
    </li>
  );
}

function GoalsCard() {
  const { data, state, reload } = useApi<Goal[]>("/api/goals");
  const [kind, setKind] = useState<Goal["kind"]>("run_time");
  const [distance, setDistance] = useState("10");
  const [time, setTime] = useState("");
  const [deadline, setDeadline] = useState("");
  const [msg, setMsg] = useState<Message | null>(null);
  const [busy, setBusy] = useState(false);

  function changeKind(next: Goal["kind"]) {
    setKind(next);
    if (next === "run_time" && !RECORD_KM.includes(Number(distance))) setDistance("10");
  }

  async function add(e: FormEvent) {
    e.preventDefault();
    const target = kind === "run_time" ? parseTime(time) : null;
    if (kind === "run_time" && target === null) return setMsg({ text: t("training.goals.badTime"), error: true });
    setBusy(true);
    try {
      await api("/api/goals", { method: "POST", body: JSON.stringify({ kind, distance_m: Number(distance) * 1000, target_s: target, deadline }) });
      setTime("");
      setDeadline("");
      setMsg({ text: t("training.goals.added") });
      reload();
    } catch (err) {
      setMsg({ text: (err as Error).message, error: true });
    } finally {
      setBusy(false);
    }
  }

  async function remove(goal: Goal) {
    if (!window.confirm(t("training.goals.confirmRemove"))) return;
    try {
      await api(`/api/goals/${goal.id}`, { method: "DELETE" });
      setMsg({ text: t("training.goals.removed") });
      reload();
    } catch (err) {
      setMsg({ text: (err as Error).message, error: true });
    }
  }

  return (
    <Card title={t("training.goals.title")}>
      <State {...state} />
      {data?.length === 0 && <p className="state">{t("training.goals.none")}</p>}
      {!!data?.length && (
        <ul className="goals">
          {data.map((g) => (
            <GoalItem key={g.id} goal={g} onRemove={() => remove(g)} />
          ))}
        </ul>
      )}
      <form className="goal-form" onSubmit={add}>
        <label>
          {t("training.goals.goal")}
          <select value={kind} onChange={(e) => changeKind(e.target.value as Goal["kind"])}>
            <option value="run_time">{t("training.goals.runTime")}</option>
            <option value="run_distance">{t("training.goals.runDistance")}</option>
          </select>
        </label>
        <label>
          {t("training.goals.distanceKm")}
          {kind === "run_time" ? (
            <select value={distance} onChange={(e) => setDistance(e.target.value)}>
              {RECORD_KM.map((d) => (
                <option key={d}>{d}</option>
              ))}
            </select>
          ) : (
            <input type="number" required min={0.1} max={500} step="any" value={distance} onChange={(e) => setDistance(e.target.value)} />
          )}
        </label>
        {kind === "run_time" && (
          <label>
            {t("training.goals.time")}
            <input required placeholder="55:00" value={time} onChange={(e) => setTime(e.target.value)} />
          </label>
        )}
        <label>
          {t("training.goals.deadline")}
          <input type="date" required min={isoDaysAgo(0)} value={deadline} onChange={(e) => setDeadline(e.target.value)} />
        </label>
        <button className="primary" disabled={busy}>
          {t("training.goals.add")}
        </button>
      </form>
      <Note message={msg} />
    </Card>
  );
}

function RecordsCard() {
  const { data, state } = useApi<RecordRow[]>("/api/training/records");
  return (
    <Card title={t("training.records.title")}>
      <State {...state} />
      {data && (
        <div className="records">
          {data.map((r) => (
            <div key={r.distance_m}>
              <h3>{km(r.distance_m)}</h3>
              {r.efforts.length === 0 && <p className="state">{t("training.records.none")}</p>}
              <ol>
                {r.efforts.map((e) => (
                  <li key={e.activity_id}>
                    <strong>{fmt.time(e.seconds)}</strong> <span className="muted small">{fmt.pace(e.seconds / 60 / (r.distance_m / 1000))}</span>
                    <div className="small">
                      <Link to={`/activities/${e.activity_id}`} state={FROM_HERE}>{e.name || fmt.type(e.activity_type)}</Link> <span className="muted">{fmt.date(e.day)}</span>
                    </div>
                  </li>
                ))}
              </ol>
            </div>
          ))}
        </div>
      )}
      <p className="muted small">{t("training.records.note")}</p>
    </Card>
  );
}

export function Training() {
  useTitle(t("training.title"));
  const { update, int } = useQuery();
  const days = int("days", 90, isRange(DASHBOARD_RANGES));
  return (
    <>
      <div className="page-head">
        <h1>{t("training.title")}</h1>
      </div>
      <LoadCard days={days} onDays={(d) => update({ days: d })} />
      <GoalsCard />
      <RecordsCard />
    </>
  );
}
