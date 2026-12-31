import { Link } from "react-router";
import { Card, State } from "../components/Card";
import { RangePicker } from "../components/RangePicker";
import { CopyForClaude } from "../components/CopyForClaude";
import { GoalsCard, RecoveryCard } from "../components/TodayCards";
import { TrendLine } from "../components/charts/TrendLine";
import type { Dashboard as D } from "../lib/types";
import { fmt, isoDaysAgo } from "../lib/format";
import { DASHBOARD_RANGES, isRange } from "../lib/ranges";
import { type TrendKey, type TrendRow, average, weekly } from "../lib/trends";
import { useApi } from "../lib/useApi";
import { useQuery } from "../lib/useQuery";
import { useTitle } from "../lib/useTitle";
import { ActivityTable } from "./Activities";

/** The "usual" values need this many days, however short the chosen range is. */
const MIN_DAYS = 30;
/** From this range on, a point per day is too dense to read. */
const WEEKLY_FROM = 365;
const RECENT = 3;

type Trend = { title: string; key: TrendKey; page: string; type?: "bar"; format: (v: number) => string; goal?: number };

const hours = (h: number) => fmt.duration(h * 3600);

function trends(goals: D["goals"]): Trend[] {
  return [
    { title: "Sleep", key: "sleep_h", page: "/sleep", type: "bar", format: hours, goal: goals.sleep_h },
    { title: "Heart rate variability", key: "hrv", page: "/body", format: (v) => `${fmt.int(v)} ms` },
    { title: "Resting heart rate", key: "resting_hr", page: "/health", format: (v) => `${fmt.int(v)} bpm` },
    { title: "Steps", key: "steps", page: "/health", type: "bar", format: fmt.int, goal: goals.steps },
    { title: "Body Battery high", key: "body_battery_high", page: "/health", format: fmt.int },
    { title: "Average stress", key: "stress_avg", page: "/health", format: fmt.int },
  ];
}

function TrendCard({ trend: t, rows, days }: Readonly<{ trend: Trend; rows: TrendRow[]; days: number }>) {
  const byWeek = days >= WEEKLY_FROM;
  // Today's steps are still being counted, so they would pull the average down.
  const avg = average(t.key === "steps" ? rows.filter((r) => r.day < isoDaysAgo(0)) : rows, t.key);
  // The other pages have no two-year range; they offer all data instead.
  const range = days > 365 ? 3650 : days;
  return (
    <Card
      title={t.title}
      actions={
        <Link to={`${t.page}?days=${range}`} aria-label={`${t.title}: details`}>
          Details
        </Link>
      }
    >
      {avg == null ? (
        <p className="state">No readings in this range.</p>
      ) : (
        <>
          <p className="trend-average">
            <b>{t.format(avg)}</b> daily average{t.goal != null && `, goal ${t.format(t.goal)}`}
          </p>
          <TrendLine
            rows={byWeek ? weekly(rows, [t.key]) : rows}
            x="day"
            height={170}
            stepDays={byWeek ? 7 : 1}
            format={t.format}
            goal={t.goal}
            series={[{ name: byWeek ? `${t.title}, weekly average` : t.title, key: t.key, type: t.type }]}
          />
        </>
      )}
    </Card>
  );
}

export function Dashboard() {
  useTitle("Dashboard");
  const { update, int } = useQuery();
  const days = int("days", 30, isRange(DASHBOARD_RANGES));
  const reviewDays = Math.min(days, 365);
  const { data, state } = useApi<D>(`/api/dashboard?days=${Math.max(days, MIN_DAYS)}`);
  const noData = !!data && !data.trend.length && !data.recent.length && Object.values(data.tiles).every((t) => !t.value);
  const rows = data?.trend.filter((r) => r.day >= isoDaysAgo(days)) ?? [];

  return (
    <>
      <div className="page-head">
        <h1>Dashboard</h1>
        <span className="muted">{new Date().toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric" })}</span>
      </div>
      <State {...state} cards={4} />
      {noData && (
        <Card title="No health data yet">
          <p>Connect Garmin or import a file, and your recovery, goals and trends will show here.</p>
          <Link to="/settings">Open Settings</Link>
        </Card>
      )}
      {data && !noData && (
        <>
          <div className="grid-2">
            <RecoveryCard tiles={data.tiles} rows={data.trend} />
            <GoalsCard tiles={data.tiles} goals={data.goals} />
          </div>
          <Card title="Recent activities" actions={<Link to="/activities">All activities</Link>}>
            {data.recent.length > 0 ? <ActivityTable items={data.recent.slice(0, RECENT)} /> : <p className="state">No activities yet.</p>}
          </Card>
          <div className="page-head trends-head">
            <h2 className="section-title">Trends</h2>
            <div className="controls">
              <RangePicker days={days} ranges={DASHBOARD_RANGES} onChange={(d) => update({ days: d })} />
              <CopyForClaude path={`/api/claude/overview?days=${reviewDays}`} label={`Review ${reviewDays} days with Claude`} />
            </div>
          </div>
          <div className="grid-3">
            {trends(data.goals).map((t) => (
              <TrendCard key={t.key} trend={t} rows={rows} days={days} />
            ))}
          </div>
        </>
      )}
    </>
  );
}
