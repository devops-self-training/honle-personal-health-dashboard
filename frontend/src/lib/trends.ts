import type { Dashboard } from "./types";
import { isoDaysAgo, shiftDay } from "./format";

export type TrendRow = Dashboard["trend"][number];
export type TrendKey = Exclude<keyof TrendRow, "day">;

const BASELINE_DAYS = 28;
/** Fewer readings than this say little about what is usual. */
const MIN_READINGS = 7;

const mean = (v: number[]) => v.reduce((a, b) => a + b, 0) / v.length;
const readings = (rows: TrendRow[], key: TrendKey) => rows.map((r) => r[key]).filter((v): v is number => v != null);

export function average(rows: TrendRow[], key: TrendKey): number | null {
  const v = readings(rows, key);
  return v.length ? mean(v) : null;
}

export function total(rows: TrendRow[], key: TrendKey): number | null {
  const v = readings(rows, key);
  return v.length ? v.reduce((a, b) => a + b, 0) : null;
}

/** The newest reading. Rows are ordered by day. */
export function latest(rows: TrendRow[], key: TrendKey): number | null {
  const v = readings(rows, key);
  return v.length ? v[v.length - 1] : null;
}

/** The average of the 28 days before `day`, and whether `value` is further from it than days normally vary (one standard deviation). */
export function compareToUsual(rows: TrendRow[], key: TrendKey, value: number | null, day?: string | null): { usual: number; side: "above" | "below" | "near" } | null {
  if (value == null || !day) return null;
  const from = shiftDay(day, -BASELINE_DAYS);
  const v = readings(rows.filter((r) => r.day >= from && r.day < day), key);
  if (v.length < MIN_READINGS) return null;
  const usual = mean(v);
  const spread = Math.sqrt(mean(v.map((x) => (x - usual) ** 2)));
  if (Math.abs(value - usual) <= spread) return { usual, side: "near" };
  return { usual, side: value > usual ? "above" : "below" };
}

/** Averages (or totals) per seven days, counted back from today so that the newest week is a full one. Each row carries the first day of its week. */
export function weekly(rows: TrendRow[], keys: TrendKey[], combine: typeof average = average): TrendRow[] {
  const today = isoDaysAgo(0);
  const weeks = new Map<number, TrendRow[]>();
  for (const r of rows) {
    const week = Math.floor((Date.parse(today) - Date.parse(r.day)) / (7 * 86_400_000));
    weeks.set(week, [...(weeks.get(week) ?? []), r]);
  }
  return [...weeks]
    .sort(([a], [b]) => b - a)
    .map(([week, days]) => ({
      day: shiftDay(today, -7 * week - 6),
      ...Object.fromEntries(keys.map((k) => [k, combine(days, k) ?? undefined])),
    }));
}
