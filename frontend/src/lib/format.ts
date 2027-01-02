import { lang, locale, t } from "./i18n";

/** Garmin activity types with a translation. Others show their Garmin name. */
const TYPES = [
  "running", "trail_running", "treadmill_running", "track_running", "walking", "hiking", "cycling", "road_biking", "mountain_biking", "indoor_cycling",
  "lap_swimming", "open_water_swimming", "strength_training", "indoor_cardio", "yoga", "other",
] as const;
type Type = (typeof TYPES)[number];

/** A number with a fixed count of decimals. Vietnamese writes 6,5 where English writes 6.5. */
function decimal(v: number, digits: number): string {
  return lang() === "vi" ? v.toLocaleString(locale(), { minimumFractionDigits: digits, maximumFractionDigits: digits }) : v.toFixed(digits);
}

export const fmt = {
  int: (v?: number | null) => (v == null ? "–" : Math.round(v).toLocaleString(locale())),
  num: (v?: number | null, digits = 1) => (v == null ? "–" : decimal(v, digits)),
  km: (m?: number | null) => {
    if (m == null) return "–";
    return `${decimal(m / 1000, m >= 100000 ? 0 : 1)} km`;
  },
  duration: (s?: number | null) => {
    if (s == null) return "–";
    // Round before splitting, so 59.8 minutes becomes 1h 00m and not 60m.
    const total = Math.round(s / 60);
    const h = Math.floor(total / 60);
    const m = total % 60;
    return h ? t("unit.hoursMinutes", { h, m: String(m).padStart(2, "0") }) : t("unit.onlyMinutes", { m });
  },
  pace: (minPerKm?: number | null) => {
    if (!minPerKm || !isFinite(minPerKm)) return "–";
    const total = Math.round(minPerKm * 60);
    return `${Math.floor(total / 60)}:${String(total % 60).padStart(2, "0")} /km`;
  },
  /** Race time: 4:05 or 1:02:30. */
  time: (s?: number | null) => {
    if (s == null) return "–";
    const total = Math.round(s);
    const [h, m, sec] = [Math.floor(total / 3600), Math.floor(total / 60) % 60, String(total % 60).padStart(2, "0")];
    return h ? `${h}:${String(m).padStart(2, "0")}:${sec}` : `${m}:${sec}`;
  },
  date: (d?: string | null) => {
    if (!d) return "–";
    const time = d.length === 10 ? d + "T00:00:00" : d;
    return new Date(time).toLocaleDateString(locale(), { month: "short", day: "numeric", year: "numeric" });
  },
  dateTime: (d?: string | null) =>
    d ? new Date(d).toLocaleString(locale(), { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" }) : "–",
  clock: (d?: string | null) => (d ? new Date(d).toLocaleTimeString(locale(), { hour: "2-digit", minute: "2-digit" }) : "–"),
  type: (type?: string | null) => {
    if (!type) return "–";
    if (TYPES.includes(type as Type)) return t(`activityType.${type as Type}`);
    return type.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
  },
};

/** Local calendar date, not UTC: the API stores days in local time. */
export function isoDate(d: Date): string {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

export function isoDaysAgo(days: number): string {
  const d = new Date();
  d.setDate(d.getDate() - days);
  return isoDate(d);
}

/** A calendar day moved by whole days. Works in UTC, so daylight saving cannot skip or repeat one. */
export function shiftDay(day: string, by: number): string {
  return new Date(Date.parse(day) + by * 86_400_000).toISOString().slice(0, 10);
}

/** "55:00" or "1:02:30" in seconds, or null. */
export function parseTime(text: string): number | null {
  const m = /^(?:(\d{1,2}):)?(\d{1,3}):([0-5]\d)$/.exec(text.trim());
  if (!m || (m[1] && Number(m[2]) > 59)) return null;
  return Number(m[1] ?? 0) * 3600 + Number(m[2]) * 60 + Number(m[3]);
}
