import { Link } from "react-router";
import { Card, State } from "../components/Card";
import { RangePicker } from "../components/RangePicker";
import { GoalsCard, RecoveryCard } from "../components/TodayCards";
import { TrendLine } from "../components/charts/TrendLine";
import type { Dashboard as D } from "../lib/types";
import { fmt, isoDaysAgo } from "../lib/format";
import { locale, t, type MessageKey } from "../lib/i18n";
import { DASHBOARD_RANGES, isRange } from "../lib/ranges";
import { type TrendKey, type TrendRow, average, latest, total, weekly } from "../lib/trends";
import { useApi } from "../lib/useApi";
import { useQuery } from "../lib/useQuery";
import { useTitle } from "../lib/useTitle";
import { ActivityTable } from "./Activities";

/** The "usual" values need this many days, however short the chosen range is. */
const MIN_DAYS = 30;
/** From this range on, a point per day is too dense to read. */
const WEEKLY_FROM = 365;
const RECENT = 3;

/** The figure above a chart. A total suits distance, where a daily average would leave out the days without an activity. */
const FIGURES = { average, total, latest };

type Trend = {
  title: MessageKey;
  key: TrendKey;
  page: string;
  type?: "bar";
  format: (v: number) => string;
  goal?: number;
  /** `latest` is for values that are not measured every day. */
  figure?: keyof typeof FIGURES;
  /** Still counting up today, so today would pull the average down. */
  counting?: boolean;
};

const hours = (h: number) => fmt.duration(h * 3600);

function trends(goals: D["goals"]): Trend[] {
  return [
    { title: "dashboard.metric.sleep", key: "sleep_h", page: "/sleep", type: "bar", format: hours, goal: goals.sleep_h },
    { title: "dashboard.metric.sleepScore", key: "sleep_score", page: "/sleep", format: fmt.int },
    { title: "dashboard.metric.hrvLong", key: "hrv", page: "/body", format: (v) => `${fmt.int(v)} ms` },
    { title: "dashboard.metric.restingHrLong", key: "resting_hr", page: "/health", format: (v) => `${fmt.int(v)} bpm` },
    { title: "dashboard.metric.steps", key: "steps", page: "/health", type: "bar", format: fmt.int, goal: goals.steps, counting: true },
    { title: "dashboard.metric.distance", key: "distance_km", page: "/activities", type: "bar", format: (v) => fmt.km(v * 1000), figure: "total" },
    // The goal is per week, so a day's share of it, as on the Calendar page.
    { title: "dashboard.metric.intensityMinutes", key: "intensity_min", page: "/health", type: "bar", format: (v) => `${fmt.int(v)} ${t("unit.min")}`, goal: Math.ceil(goals.week_intensity_min / 7), counting: true },
    { title: "dashboard.metric.bodyBatteryHigh", key: "body_battery_high", page: "/health", format: fmt.int },
    { title: "dashboard.metric.stressAvg", key: "stress_avg", page: "/health", format: fmt.int },
    { title: "dashboard.metric.vo2max", key: "vo2max", page: "/body", format: (v) => fmt.num(v), figure: "latest" },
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

function TrendChart({ trend, rows, days }: Readonly<{ trend: Trend; rows: TrendRow[]; days: number }>) {
  const title = t(trend.title);
  const series = { name: title, key: trend.key, type: trend.type };
  const look = { x: "day" as const, height: 170, format: trend.format, goal: trend.goal, sparse: trend.figure === "latest" };
  if (days < WEEKLY_FROM) return <TrendLine {...look} rows={rows} series={[series]} />;
  if (trend.figure === "total") {
    // The oldest week is cut short by the range, which would make its total look low.
    const fullWeeks = rows.filter((r) => r.day > isoDaysAgo(days - (days % 7)));
    return <TrendLine {...look} stepDays={7} rows={weekly(fullWeeks, [trend.key], total)} series={[{ ...series, name: t("dashboard.trend.weeklyTotal", { title }) }]} />;
  }
  return <TrendLine {...look} stepDays={7} rows={weekly(rows, [trend.key])} series={[{ ...series, name: t("dashboard.trend.weekly", { title }) }]} />;
}

function TrendCard({ trend, rows, days }: Readonly<{ trend: Trend; rows: TrendRow[]; days: number }>) {
  const title = t(trend.title);
  const kind = trend.figure ?? "average";
  const figure = FIGURES[kind](trend.counting ? rows.filter((r) => r.day < isoDaysAgo(0)) : rows, trend.key);
  const summary = trend.goal == null ? t(`dashboard.trend.${kind}`) : t("dashboard.trend.averageGoal", { goal: trend.format(trend.goal) });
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
          <TrendChart trend={trend} rows={rows} days={days} />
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
