import { Link, useLocation } from "react-router";
import { Card, State } from "../components/Card";
import { HabitChart } from "../components/HabitChart";
import { StatTile } from "../components/StatTile";
import { fmt, isoDate } from "../lib/format";
import { locale, t, type MessageKey } from "../lib/i18n";
import type { Activity, Daily, DayInfo, SleepRow } from "../lib/types";
import { useApi } from "../lib/useApi";
import { useQuery } from "../lib/useQuery";
import { useTitle } from "../lib/useTitle";

const WEEKDAYS: MessageKey[] = ["dashboard.cal.mon", "dashboard.cal.tue", "dashboard.cal.wed", "dashboard.cal.thu", "dashboard.cal.fri", "dashboard.cal.sat", "dashboard.cal.sun"];
/** Activities named in one day cell; the rest are counted. */
const MAX_IN_CELL = 2;

function typeColor(type: string): string {
  if (/run/.test(type)) return "var(--ring-run)";
  if (/cycl|bik/.test(type)) return "var(--ring-intensity)";
  if (/walk|hik/.test(type)) return "var(--ring-sleep)";
  if (/swim/.test(type)) return "var(--ring-battery)";
  if (/strength|gym|training/.test(type)) return "var(--ring-time)";
  return "var(--ring-week)";
}

/** Weeks of a month, Monday first. Null pads the days that belong to other months. */
function monthWeeks(year: number, month: number): (string | null)[][] {
  const lead = (new Date(year, month, 1).getDay() + 6) % 7;
  const length = new Date(year, month + 1, 0).getDate();
  const cells: (string | null)[] = Array.from({ length: lead }, () => null);
  for (let d = 1; d <= length; d++) cells.push(isoDate(new Date(year, month, d)));
  while (cells.length % 7) cells.push(null);
  return Array.from({ length: cells.length / 7 }, (_, w) => cells.slice(w * 7, w * 7 + 7));
}

/** Vietnamese month names start in lower case, but this one is a heading. */
const monthName = (year: number, month: number) => new Date(year, month, 1).toLocaleDateString(locale(), { month: "long", year: "numeric" }).replace(/^./, (c) => c.toUpperCase());
const longDate = (day: string) => new Date(day + "T00:00:00").toLocaleDateString(locale(), { weekday: "long", month: "long", day: "numeric" });
const sum = (items: Activity[], key: "distance_m" | "duration_s") => items.reduce((n, a) => n + (a[key] ?? 0), 0);

function DayCell({ day, info, today, selected, onSelect }: { day: string; info: DayInfo; today: boolean; selected: boolean; onSelect: () => void }) {
  const { activities, daily, sleep } = info;
  const label = [
    longDate(day),
    activities.length ? t(activities.length === 1 ? "dashboard.cal.activities.one" : "dashboard.cal.activities.other", { n: activities.length }) : null,
    daily?.steps != null ? t("dashboard.cal.steps", { n: fmt.int(daily.steps) }) : null,
    sleep?.score != null ? t("dashboard.cal.sleepScoreAria", { n: fmt.int(sleep.score) }) : null,
  ];
  return (
    <button className={`day${selected ? " on" : ""}`} aria-pressed={selected} aria-current={today ? "date" : undefined} aria-label={label.filter(Boolean).join(", ")} onClick={onSelect}>
      <span className="day-number">{Number(day.slice(8))}</span>
      <span className="day-activities">
        {activities.slice(0, MAX_IN_CELL).map((a) => (
          <span key={a.id} className="day-activity">
            <i style={{ background: typeColor(a.activity_type) }} />
            <span>{a.distance_m ? fmt.km(a.distance_m) : fmt.duration(a.duration_s)}</span>
          </span>
        ))}
        {activities.length > MAX_IN_CELL && <span className="day-more">+{activities.length - MAX_IN_CELL}</span>}
      </span>
      <span className="day-stats">
        {daily?.steps != null && <span>{t("dashboard.cal.steps", { n: fmt.int(daily.steps) })}</span>}
        {sleep?.score != null && <span>{t("dashboard.cal.sleepCell", { n: fmt.int(sleep.score) })}</span>}
      </span>
    </button>
  );
}

function DayDetails({ day, info, from }: { day: string; info: DayInfo; from: string }) {
  const { activities, daily, sleep } = info;
  return (
    <Card title={longDate(day)}>
      {!activities.length && !daily && !sleep && <p className="state">{t("dashboard.cal.noData")}</p>}
      {(daily || sleep) && (
        <dl className="day-facts">
          {[
            [t("dashboard.metric.steps"), fmt.int(daily?.steps)],
            [t("dashboard.metric.sleep"), fmt.duration(sleep?.duration_s)],
            [t("dashboard.metric.sleepScore"), fmt.int(sleep?.score)],
            [t("dashboard.metric.restingHr"), daily?.resting_hr != null ? `${fmt.int(daily.resting_hr)} bpm` : "–"],
            [t("dashboard.metric.stress"), fmt.int(daily?.stress_avg)],
            [t("dashboard.metric.bodyBattery"), fmt.int(daily?.body_battery_high)],
            [t("dashboard.metric.intensity"), daily?.intensity_minutes != null ? `${fmt.int(daily.intensity_minutes)} ${t("unit.min")}` : "–"],
          ].map(([name, value]) => (
            <div key={name}>
              <dt>{name}</dt>
              <dd>{value}</dd>
            </div>
          ))}
        </dl>
      )}
      {activities.length > 0 && (
        <ul className="day-list">
          {activities.map((a) => (
            <li key={a.id}>
              <i style={{ background: typeColor(a.activity_type) }} />
              <div>
                <Link to={`/activities/${a.id}`} state={{ from }}>
                  {a.name || fmt.type(a.activity_type)}
                </Link>
                <div className="muted small">
                  {[a.name ? fmt.type(a.activity_type) : null, fmt.clock(a.start_local), a.distance_m ? fmt.km(a.distance_m) : null, fmt.duration(a.duration_s)].filter(Boolean).join(" · ")}
                </div>
              </div>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

type MaybeRows<T> = T[] | null | undefined;

/** Everything recorded on each of `days`; rows of other days are left out. */
function groupByDay(days: string[], activities: MaybeRows<Activity>, daily: MaybeRows<Daily>, sleep: MaybeRows<SleepRow>): Map<string, DayInfo> {
  const byDay = new Map<string, DayInfo>(days.map((d) => [d, { activities: [] }]));
  // Newest first from the API; a day reads better in the order it happened.
  for (const a of [...(activities ?? [])].reverse()) byDay.get(a.start_local.slice(0, 10))?.activities.push(a);
  for (const d of daily ?? []) {
    const info = byDay.get(d.day);
    if (info) info.daily = d;
  }
  for (const s of sleep ?? []) {
    const info = byDay.get(s.day);
    if (info) info.sleep = s;
  }
  return byDay;
}

/** One month: activities, steps and sleep per day, details for the selected day, and habits. */
export function Calendar() {
  useTitle(t("dashboard.nav.calendar"));
  const { params, update } = useQuery();
  const { pathname, search } = useLocation();
  const today = isoDate(new Date());
  const thisMonth = today.slice(0, 7);

  const wanted = params.get("month") ?? "";
  const month = /^20\d\d-(0[1-9]|1[0-2])$/.test(wanted) && wanted <= thisMonth ? wanted : thisMonth;
  const [y, m] = [Number(month.slice(0, 4)), Number(month.slice(5)) - 1];
  const weeks = monthWeeks(y, m);
  const days = weeks.flat().filter((d): d is string => d !== null);
  const chosen = params.get("day") ?? "";
  const selected = days.includes(chosen) ? chosen : month === thisMonth ? today : null;

  // The API filters activities by UTC time, so ask for a day either side and group by local day here.
  const activities = useApi<{ total: number; items: Activity[] }>(`/api/activities?from=${isoDate(new Date(y, m, 0))}&to=${isoDate(new Date(y, m + 1, 1))}&limit=500`);
  const daily = useApi<Daily[]>(`/api/health/daily?from=${days[0]}&to=${days[days.length - 1]}`);
  const sleep = useApi<SleepRow[]>(`/api/sleep?from=${days[0]}&to=${days[days.length - 1]}`);
  const goals = useApi<Record<"steps_goal" | "sleep_target_h" | "week_intensity_goal_min", number>>("/api/settings");
  const sources = [activities, daily, sleep, goals];

  const byDay = groupByDay(days, activities.data?.items, daily.data, sleep.data);

  const inMonth = [...byDay.values()].flatMap((d) => d.activities);
  const nights = [...byDay.values()].map((d) => d.sleep?.duration_s).filter((v): v is number => v != null);
  const steps = [...byDay.values()].map((d) => d.daily?.steps).filter((v): v is number => v != null);
  const mean = (v: number[]) => (v.length ? v.reduce((a, b) => a + b, 0) / v.length : null);

  const go = (offset: number) => {
    const target = isoDate(new Date(y, m + offset, 1)).slice(0, 7);
    update({ month: target === thisMonth ? null : target, day: null });
  };

  return (
    <>
      <div className="page-head">
        <h1>{t("dashboard.nav.calendar")}</h1>
        <div className="controls">
          <button onClick={() => go(-1)} aria-label={t("dashboard.cal.prevMonth")} disabled={month === "2000-01"}>
            ←
          </button>
          <strong className="month-name" aria-live="polite">
            {monthName(y, m)}
          </strong>
          <button onClick={() => go(1)} aria-label={t("dashboard.cal.nextMonth")} disabled={month === thisMonth}>
            →
          </button>
          <button onClick={() => update({ month: null, day: null })} disabled={month === thisMonth && selected === today}>
            {t("dashboard.cal.today")}
          </button>
        </div>
      </div>
      <State
        error={sources.find((s) => s.error)?.error}
        refreshing={sources.some((s) => s.loading)}
        onRetry={() => sources.filter((s) => s.error).forEach((s) => s.reload())}
      />
      <div className="tiles">
        <StatTile label={t("dashboard.nav.activities")} value={activities.fresh ? fmt.int(inMonth.length) : "–"} />
        <StatTile label={t("dashboard.cal.distance")} value={activities.fresh ? fmt.km(sum(inMonth, "distance_m")) : "–"} />
        <StatTile label={t("dashboard.cal.activeTime")} value={activities.fresh ? fmt.duration(sum(inMonth, "duration_s")) : "–"} />
        <StatTile label={t("dashboard.cal.avgSteps")} value={daily.fresh ? fmt.int(mean(steps)) : "–"} />
        <StatTile label={t("dashboard.cal.avgSleep")} value={sleep.fresh ? fmt.duration(mean(nights)) : "–"} />
      </div>
      <div className="calendar-layout">
        <Card>
          <table className="calendar" aria-label={t("dashboard.cal.daysOfMonth")}>
            <thead>
              <tr>
                {WEEKDAYS.map((d) => (
                  <th key={d} scope="col">
                    {t(d)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {weeks.map((week, w) => (
                <tr key={w}>
                  {week.map((day, i) => (
                    <td key={i}>{day && <DayCell day={day} info={byDay.get(day)!} today={day === today} selected={day === selected} onSelect={() => update({ day })} />}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
        {selected ? (
          <DayDetails day={selected} info={byDay.get(selected)!} from={pathname + search} />
        ) : (
          <Card title={t("dashboard.cal.dayDetails")}>
            <p className="state">{t("dashboard.cal.chooseDay")}</p>
          </Card>
        )}
      </div>
      {goals.data && <HabitChart days={byDay} goals={goals.data} today={today} />}
    </>
  );
}
