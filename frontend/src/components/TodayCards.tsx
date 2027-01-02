import { Link } from "react-router";
import { fmt, isoDaysAgo } from "../lib/format";
import { t } from "../lib/i18n";
import { type TrendKey, type TrendRow, compareToUsual } from "../lib/trends";
import type { Dashboard, Tile } from "../lib/types";
import { Card } from "./Card";

/** When a reading is from: nothing for today, so only older values carry a date. */
function asOf(date?: string | null): string | undefined {
  if (!date || date >= isoDaysAgo(0)) return undefined;
  return date === isoDaysAgo(1) ? t("dashboard.today.yesterday") : fmt.date(date);
}

type ReadingProps = {
  label: string;
  tile: Tile;
  to: string;
  format?: (v: number | null) => string;
  unit?: string;
  /** Where to find earlier values, and which direction is the good one. */
  baseline?: { rows: TrendRow[]; key: TrendKey; better: "higher" | "lower" };
};

/** One measurement with its usual value, so the number means something on its own. */
function Reading({ label, tile, to, format = fmt.int, unit, baseline }: Readonly<ReadingProps>) {
  const compared = baseline && compareToUsual(baseline.rows, baseline.key, tile.value, tile.date);
  const goodSide = baseline?.better === "higher" ? "above" : "below";
  let tone = "";
  if (compared && compared.side !== "near") tone = compared.side === goodSide ? " good" : " warn";
  const note = asOf(tile.date);
  return (
    <li>
      <Link to={to} className="reading">
        <span className="reading-label">{label}</span>
        <span className="reading-value">
          {format(tile.value)}
          {unit && tile.value != null && <small> {unit}</small>}
        </span>
        {compared && (
          <span className={`reading-note${tone}`}>
            {t(`dashboard.today.${compared.side}`, { usual: format(compared.usual) })}
          </span>
        )}
        {note && <span className="reading-note">{note}</span>}
        {tile.value == null && <span className="reading-note">{t("dashboard.today.noReading")}</span>}
      </Link>
    </li>
  );
}

/** How the body is doing: each reading against the 28 days before it. */
export function RecoveryCard({ tiles, rows }: Readonly<{ tiles: Dashboard["tiles"]; rows: TrendRow[] }>) {
  return (
    <Card title={t("dashboard.today.recovery")}>
      <ul className="readings">
        <Reading label={t("dashboard.metric.sleepScore")} tile={tiles.sleep_score} to="/sleep" baseline={{ rows, key: "sleep_score", better: "higher" }} />
        <Reading label={t("dashboard.metric.hrvLong")} tile={tiles.hrv} unit="ms" to="/body" baseline={{ rows, key: "hrv", better: "higher" }} />
        <Reading label={t("dashboard.metric.restingHrLong")} tile={tiles.resting_hr} unit="bpm" to="/health" baseline={{ rows, key: "resting_hr", better: "lower" }} />
        <Reading label={t("dashboard.metric.bodyBatteryHigh")} tile={tiles.body_battery} to="/health" baseline={{ rows, key: "body_battery_high", better: "higher" }} />
        <Reading label={t("dashboard.metric.stressAvg")} tile={tiles.stress} to="/health" baseline={{ rows, key: "stress_avg", better: "lower" }} />
        <Reading label="VO₂ max" tile={tiles.vo2max} format={fmt.num} to="/body" />
      </ul>
    </Card>
  );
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

type GoalProps = { label: string; tile: Tile; goal: number; format: (v: number | null) => string; unit?: string; color: string; to: string };

function GoalRow({ label, tile, goal, format, unit, color, to }: Readonly<GoalProps>) {
  const share = tile.value == null || goal <= 0 ? 0 : Math.min(1, Math.max(0, tile.value / goal));
  const note = asOf(tile.date);
  return (
    <li>
      <Link to={to} className="goal-row">
        <span className="goal-row-label">
          {label}
          {note && <small>{note}</small>}
        </span>
        <span className="goal-row-value">
          <Bold text={t("dashboard.goals.progress", { goal: format(goal) })} value={format(tile.value)} />
          {unit && ` ${unit}`}
          {share === 1 && <span className="goal-row-done">{t("dashboard.goals.reached")}</span>}
        </span>
        <span className="goal-row-bar" aria-hidden="true">
          <span style={{ width: `${share * 100}%`, background: color }} />
        </span>
      </Link>
    </li>
  );
}

const km = (m: number | null) => fmt.num(m == null ? null : m / 1000);

/** Progress towards the goals from Settings. */
export function GoalsCard({ tiles, goals }: Readonly<{ tiles: Dashboard["tiles"]; goals: Dashboard["goals"] }>) {
  return (
    <Card title={t("dashboard.goals.title")} actions={<Link to="/settings">{t("dashboard.goals.edit")}</Link>}>
      <ul className="goal-rows">
        <GoalRow label={t("dashboard.metric.steps")} tile={tiles.steps} goal={goals.steps} format={fmt.int} color="var(--ring-steps)" to="/health" />
        <GoalRow label={t("dashboard.metric.sleep")} tile={tiles.sleep_s} goal={goals.sleep_h * 3600} format={fmt.duration} color="var(--ring-time)" to="/sleep" />
        <GoalRow label={t("dashboard.goals.intensity7")} tile={tiles.week_intensity_min} goal={goals.week_intensity_min} format={fmt.int} unit={t("unit.min")} color="var(--ring-intensity)" to="/health" />
        <GoalRow label={t("dashboard.goals.distance7")} tile={tiles.week_distance_m} goal={goals.week_km * 1000} format={km} unit="km" color="var(--ring-week)" to="/activities" />
        <GoalRow label={t("dashboard.goals.lastRun")} tile={tiles.last_run_m} goal={goals.run_km * 1000} format={km} unit="km" color="var(--ring-run)" to="/training" />
      </ul>
    </Card>
  );
}
