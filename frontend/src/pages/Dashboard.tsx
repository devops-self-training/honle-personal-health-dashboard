import { Link } from "react-router";
import { Card, State } from "../components/Card";
import { RangePicker } from "../components/RangePicker";
import { GoalsCard, RecoveryCard } from "../components/TodayCards";
import { TrendLine } from "../components/charts/TrendLine";
import type { Dashboard as D } from "../lib/types";
import { fmt, isoDaysAgo } from "../lib/format";
import { locale, t, type MessageKey } from "../lib/i18n";
import { DASHBOARD_RANGES, isRange } from "../lib/ranges";
import { type TrendKey, type TrendRow, average, total, weekly } from "../lib/trends";
import { useApi } from "../lib/useApi";
import { useQuery } from "../lib/useQuery";
import { useTitle } from "../lib/useTitle";
import { ActivityTable } from "./Activities";

/** The "usual" values need this many days, however short the chosen range is. */
const MIN_DAYS = 30;
/** From this range on, a point per day is too dense to read. */
const WEEKLY_FROM = 365;
const RECENT = 3;

/** `total` adds the days up: a daily average would leave out the days without an activity. */
type Trend = { title: MessageKey; key: TrendKey; page: string; type?: "bar"; format: (v: number) => string; goal?: number; total?: boolean };

const hours = (h: number) => fmt.duration(h * 3600);

function trends(goals: D["goals"]): Trend[] {
  return [
    { title: "dashboard.metric.sleep", key: "sleep_h", page: "/sleep", type: "bar", format: hours, goal: goals.sleep_h },
    { title: "dashboard.metric.sleepScore", key: "sleep_score", page: "/sleep", format: fmt.int },
    { title: "dashboard.metric.hrvLong", key: "hrv", page: "/body", format: (v) => `${fmt.int(v)} ms` },
    { title: "dashboard.metric.restingHrLong", key: "resting_hr", page: "/health", format: (v) => `${fmt.int(v)} bpm` },
    { title: "dashboard.metric.steps", key: "steps", page: "/health", type: "bar", format: fmt.int, goal: goals.steps },
    { title: "dashboard.metric.distance", key: "distance_km", page: "/activities", type: "bar", format: (v) => fmt.km(v * 1000), total: true },
    { title: "dashboard.metric.bodyBatteryHigh", key: "body_battery_high", page: "/health", format: fmt.int },
    { title: "dashboard.metric.stressAvg", key: "stress_avg", page: "/health", format: fmt.int },
  ];
}

/** A sentence with one value in bold, in the word order of the current language. */
function Bold({ text, value }: Readonly<{ text: string; value: string }>) {
  const [before, after] = text.split("{value}");
  return (
    <>
      {before}
      <b>{value}</b>
      {after}
    </>
  );
}

function TrendCard({ trend, rows, days }: Readonly<{ trend: Trend; rows: TrendRow[]; days: number }>) {
  const byWeek = days >= WEEKLY_FROM;
  const title = t(trend.title);
  const combine = trend.total ? total : average;
  // Today's steps are still being counted, so they would pull the average down.
  const figure = combine(trend.key === "steps" ? rows.filter((r) => r.day < isoDaysAgo(0)) : rows, trend.key);
  let summary = t(trend.total ? "dashboard.trend.total" : "dashboard.trend.average");
  if (trend.goal != null) summary = t("dashboard.trend.averageGoal", { goal: trend.format(trend.goal) });
  // The oldest week is cut short by the range, which would make its total look low.
  const weekRows = trend.total ? rows.filter((r) => r.day > isoDaysAgo(days - (days % 7))) : rows;
  // The other pages have no two-year range; they offer all data instead.
  const range = days > 365 ? 3650 : days;
  return (
    <Card
      title={title}
      actions={
        <Link to={`${trend.page}?days=${range}`} aria-label={t("dashboard.trend.detailsAria", { title })}>
          {t("dashboard.trend.details")}
        </Link>
      }
    >
      {figure == null ? (
        <p className="state">{t("dashboard.trend.noReadings")}</p>
      ) : (
        <>
          <p className="trend-average">
            <Bold text={summary} value={trend.format(figure)} />
          </p>
          <TrendLine
            rows={byWeek ? weekly(weekRows, [trend.key], combine) : rows}
            x="day"
            height={170}
            stepDays={byWeek ? 7 : 1}
            format={trend.format}
            goal={trend.goal}
            series={[{ name: byWeek ? t(trend.total ? "dashboard.trend.weeklyTotal" : "dashboard.trend.weekly", { title }) : title, key: trend.key, type: trend.type }]}
          />
        </>
      )}
    </Card>
  );
}

export function Dashboard() {
  useTitle(t("dashboard.nav.dashboard"));
  const { update, int } = useQuery();
  const days = int("days", 30, isRange(DASHBOARD_RANGES));
  const { data, state } = useApi<D>(`/api/dashboard?days=${Math.max(days, MIN_DAYS)}`);
  const noData = !!data && !data.trend.length && !data.recent.length && Object.values(data.tiles).every((tile) => !tile.value);
  const rows = data?.trend.filter((r) => r.day >= isoDaysAgo(days)) ?? [];

  return (
    <>
      <div className="page-head">
        <h1>{t("dashboard.nav.dashboard")}</h1>
        <span className="muted">{new Date().toLocaleDateString(locale(), { weekday: "long", month: "long", day: "numeric" })}</span>
      </div>
      <State {...state} cards={4} />
      {noData && (
        <Card title={t("dashboard.empty.title")}>
          <p>{t("dashboard.empty.text")}</p>
          <Link to="/settings">{t("dashboard.empty.openSettings")}</Link>
        </Card>
      )}
      {data && !noData && (
        <>
          <div className="grid-2">
            <RecoveryCard tiles={data.tiles} rows={data.trend} />
            <GoalsCard tiles={data.tiles} goals={data.goals} />
          </div>
          <Card title={t("dashboard.recent.title")} actions={<Link to="/activities">{t("dashboard.recent.all")}</Link>}>
            {data.recent.length > 0 ? <ActivityTable items={data.recent.slice(0, RECENT)} /> : <p className="state">{t("dashboard.recent.none")}</p>}
          </Card>
          <div className="page-head trends-head">
            <h2 className="section-title">{t("dashboard.trends")}</h2>
            <div className="controls">
              <RangePicker days={days} ranges={DASHBOARD_RANGES} onChange={(d) => update({ days: d })} />
            </div>
          </div>
          <div className="grid-3">
            {trends(data.goals).map((trend) => (
              <TrendCard key={trend.key} trend={trend} rows={rows} days={days} />
            ))}
          </div>
        </>
      )}
    </>
  );
}
