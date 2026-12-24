import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { Card, State } from "../components/Card";
import { Note, type Message } from "../components/Note";
import { RangePicker } from "../components/RangePicker";
import { StatTile } from "../components/StatTile";
import { TrendLine } from "../components/charts/TrendLine";
import { api } from "../lib/api";
import { fmt, isoDaysAgo, parseTime } from "../lib/format";
import { DASHBOARD_RANGES, isRange } from "../lib/ranges";
import type { Goal, RecordRow, TrainingLoad } from "../lib/types";
import { useApi } from "../lib/useApi";
import { useQuery } from "../lib/useQuery";
import { useTitle } from "../lib/useTitle";

const RECORD_KM = [1, 5, 10];
const FROM_HERE = { from: "/training" };

const STATUS: Record<NonNullable<TrainingLoad["status"]>, [string, string]> = {
  low: ["Lighter than usual", "Fine for a recovery week. Longer than that, fitness slowly drops."],
  steady: ["In your usual range", "This week is not far from what your body is used to."],
  rising: ["Building up", "This week is clearly harder than usual. Keep the next sessions easy if you feel tired."],
  high: ["Much harder than usual", "This week is over 1.5 times your usual load. Consider easier days before adding more."],
};

function LoadCard({ days, onDays }: { days: number; onDays: (d: number) => void }) {
  const { data, state } = useApi<TrainingLoad>(`/api/training/load?days=${days}`);
  const status = data?.status ? STATUS[data.status] : null;
  const none = !!data && !data.trend.some((t) => t.week > 0);
  return (
    <Card title="Training load" actions={<RangePicker days={days} ranges={DASHBOARD_RANGES} onChange={onDays} />}>
      <State {...state} empty={none} />
      {data && !none && (
        <>
          <div className="tiles">
            <StatTile label="Last 7 days" value={fmt.int(data.week)} sub={`to ${fmt.date(data.as_of)}`} />
            <StatTile label="Usual week" value={fmt.int(data.usual_week)} sub="average of 28 days" />
            <StatTile label="Compared" value={data.ratio != null ? `${Math.round(data.ratio * 100)}%` : "–"} sub="of your usual week" />
          </div>
          <p className="load-status">
            {status ? (
              <>
                <strong>{status[0]}.</strong> {status[1]}
              </>
            ) : (
              "The comparison needs 28 days of activity history."
            )}
          </p>
          <TrendLine
            rows={data.trend}
            x="day"
            series={[
              { name: "Last 7 days", key: "week" },
              { name: "Usual week", key: "usual_week" },
            ]}
          />
          <p className="muted small">
            Load is minutes of activity weighted by average heart rate, using the max and resting heart rate in <Link to="/settings">Settings</Link>. General guidance, not medical advice.
            {data.activities_without_hr > 0 && ` ${data.activities_without_hr} ${data.activities_without_hr === 1 ? "activity" : "activities"} in the last 28 days had no heart rate and are not counted.`}
          </p>
        </>
      )}
    </Card>
  );
}

const km = (m: number) => `${Number((m / 1000).toFixed(2))} km`;

/** What is still missing for a goal, or null when it is reached or there is no run to compare. */
function goalGap(goal: Goal): string | null {
  if (goal.best == null || goal.status === "achieved") return null;
  if (goal.kind === "run_time") return `${fmt.time(goal.best - goal.target_s!)} to gain`;
  return `${km(goal.distance_m - goal.best)} to go`;
}

function goalStatus(goal: Goal): string {
  if (goal.status === "achieved") return "Achieved";
  if (goal.status === "missed") return "Missed";
  if (goal.days_left === 0) return "Last day";
  return `${goal.days_left} ${goal.days_left === 1 ? "day" : "days"} left`;
}

function goalBest(goal: Goal): string {
  if (goal.best == null) return "No matching run yet";
  return `Best so far ${goal.kind === "run_time" ? fmt.time(goal.best) : km(goal.best)}`;
}

function GoalItem({ goal, onRemove }: { goal: Goal; onRemove: () => void }) {
  const title = goal.kind === "run_time" ? `${km(goal.distance_m)} in ${fmt.time(goal.target_s)}` : `Run ${km(goal.distance_m)} in one go`;
  const best = goalBest(goal);
  const gap = goalGap(goal);
  return (
    <li className="goal">
      <div>
        <strong>{title}</strong> <span className="muted">by {fmt.date(goal.deadline)}</span>
        <div className="small">
          {goal.best_activity_id != null ? <Link to={`/activities/${goal.best_activity_id}`} state={FROM_HERE}>{best}</Link> : <span className="muted">{best}</span>}
          {gap && <span className="muted"> · {gap}</span>}
        </div>
      </div>
      <span className={`goal-status ${goal.status}`}>{goalStatus(goal)}</span>
      <button className="link danger" onClick={onRemove} aria-label={`Remove goal: ${title}`}>
        Remove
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
    if (kind === "run_time" && target === null) return setMsg({ text: "Enter the time as minutes:seconds or hours:minutes:seconds, for example 55:00.", error: true });
    setBusy(true);
    try {
      await api("/api/goals", { method: "POST", body: JSON.stringify({ kind, distance_m: Number(distance) * 1000, target_s: target, deadline }) });
      setTime("");
      setDeadline("");
      setMsg({ text: "Goal added" });
      reload();
    } catch (err) {
      setMsg({ text: (err as Error).message, error: true });
    } finally {
      setBusy(false);
    }
  }

  async function remove(goal: Goal) {
    if (!window.confirm("Remove this goal?")) return;
    try {
      await api(`/api/goals/${goal.id}`, { method: "DELETE" });
      setMsg({ text: "Goal removed" });
      reload();
    } catch (err) {
      setMsg({ text: (err as Error).message, error: true });
    }
  }

  return (
    <Card title="Goals">
      <State {...state} />
      {data?.length === 0 && <p className="state">No goals yet. Runs from the day you add a goal until its deadline count.</p>}
      {!!data?.length && (
        <ul className="goals">
          {data.map((g) => (
            <GoalItem key={g.id} goal={g} onRemove={() => remove(g)} />
          ))}
        </ul>
      )}
      <form className="goal-form" onSubmit={add}>
        <label>
          Goal
          <select value={kind} onChange={(e) => changeKind(e.target.value as Goal["kind"])}>
            <option value="run_time">Run a time</option>
            <option value="run_distance">Run a distance</option>
          </select>
        </label>
        <label>
          Distance (km)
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
            Time
            <input required placeholder="55:00" value={time} onChange={(e) => setTime(e.target.value)} />
          </label>
        )}
        <label>
          Deadline
          <input type="date" required min={isoDaysAgo(0)} value={deadline} onChange={(e) => setDeadline(e.target.value)} />
        </label>
        <button className="primary" disabled={busy}>
          Add goal
        </button>
      </form>
      <Note message={msg} />
    </Card>
  );
}

function RecordsCard() {
  const { data, state } = useApi<RecordRow[]>("/api/training/records");
  return (
    <Card title="Personal records">
      <State {...state} />
      {data && (
        <div className="records">
          {data.map((r) => (
            <div key={r.distance_m}>
              <h3>{km(r.distance_m)}</h3>
              {r.efforts.length === 0 && <p className="state">No run this long yet.</p>}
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
      <p className="muted small">The fastest stretch inside any run, pauses included. Runs without a GPS or speed track are not counted.</p>
    </Card>
  );
}

export function Training() {
  useTitle("Training");
  const { update, int } = useQuery();
  const days = int("days", 90, isRange(DASHBOARD_RANGES));
  return (
    <>
      <div className="page-head">
        <h1>Training</h1>
      </div>
      <LoadCard days={days} onDays={(d) => update({ days: d })} />
      <GoalsCard />
      <RecordsCard />
    </>
  );
}
