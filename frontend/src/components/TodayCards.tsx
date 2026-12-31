import { Link } from "react-router";
import { fmt, isoDaysAgo } from "../lib/format";
import { type TrendKey, type TrendRow, compareToUsual } from "../lib/trends";
import type { Dashboard, Tile } from "../lib/types";
import { Card } from "./Card";

/** When a reading is from: nothing for today, so only older values carry a date. */
function asOf(date?: string | null): string | undefined {
  if (!date || date >= isoDaysAgo(0)) return undefined;
  return date === isoDaysAgo(1) ? "Yesterday" : fmt.date(date);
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
            {{ above: "Above", below: "Below", near: "Near" }[compared.side]} usual ({format(compared.usual)})
          </span>
        )}
        {note && <span className="reading-note">{note}</span>}
        {tile.value == null && <span className="reading-note">No reading yet</span>}
      </Link>
    </li>
  );
}

/** How the body is doing: each reading against the 28 days before it. */
export function RecoveryCard({ tiles: t, rows }: Readonly<{ tiles: Dashboard["tiles"]; rows: TrendRow[] }>) {
  return (
    <Card title="Recovery">
      <ul className="readings">
        <Reading label="Sleep score" tile={t.sleep_score} to="/sleep" baseline={{ rows, key: "sleep_score", better: "higher" }} />
        <Reading label="Heart rate variability" tile={t.hrv} unit="ms" to="/body" baseline={{ rows, key: "hrv", better: "higher" }} />
        <Reading label="Resting heart rate" tile={t.resting_hr} unit="bpm" to="/health" baseline={{ rows, key: "resting_hr", better: "lower" }} />
        <Reading label="Body Battery high" tile={t.body_battery} to="/health" baseline={{ rows, key: "body_battery_high", better: "higher" }} />
        <Reading label="Average stress" tile={t.stress} to="/health" baseline={{ rows, key: "stress_avg", better: "lower" }} />
        <Reading label="VO₂ max" tile={t.vo2max} format={fmt.num} to="/body" />
      </ul>
    </Card>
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
          <b>{format(tile.value)}</b> of {format(goal)}
          {unit && ` ${unit}`}
          {share === 1 && <span className="goal-row-done">, reached</span>}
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
export function GoalsCard({ tiles: t, goals }: Readonly<{ tiles: Dashboard["tiles"]; goals: Dashboard["goals"] }>) {
  return (
    <Card title="Goals" actions={<Link to="/settings">Edit goals</Link>}>
      <ul className="goal-rows">
        <GoalRow label="Steps" tile={t.steps} goal={goals.steps} format={fmt.int} color="var(--ring-steps)" to="/health" />
        <GoalRow label="Sleep" tile={t.sleep_s} goal={goals.sleep_h * 3600} format={fmt.duration} color="var(--ring-time)" to="/sleep" />
        <GoalRow label="Intensity, 7 days" tile={t.week_intensity_min} goal={goals.week_intensity_min} format={fmt.int} unit="min" color="var(--ring-intensity)" to="/health" />
        <GoalRow label="Distance, 7 days" tile={t.week_distance_m} goal={goals.week_km * 1000} format={km} unit="km" color="var(--ring-week)" to="/activities" />
        <GoalRow label="Last run" tile={t.last_run_m} goal={goals.run_km * 1000} format={km} unit="km" color="var(--ring-run)" to="/training" />
      </ul>
    </Card>
  );
}
