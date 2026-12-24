export const fmt = {
  int: (v?: number | null) => (v == null ? "–" : Math.round(v).toLocaleString()),
  num: (v?: number | null, digits = 1) => (v == null ? "–" : v.toFixed(digits)),
  km: (m?: number | null) => (m == null ? "–" : `${(m / 1000).toFixed(m >= 100000 ? 0 : 1)} km`),
  duration: (s?: number | null) => {
    if (s == null) return "–";
    // Round before splitting, so 59.8 minutes becomes 1h 00m and not 60m.
    const total = Math.round(s / 60);
    const h = Math.floor(total / 60);
    const m = total % 60;
    return h ? `${h}h ${String(m).padStart(2, "0")}m` : `${m}m`;
  },
  pace: (minPerKm?: number | null) => {
    if (!minPerKm || !isFinite(minPerKm)) return "–";
    const total = Math.round(minPerKm * 60);
    return `${Math.floor(total / 60)}:${String(total % 60).padStart(2, "0")} /km`;
  },
  date: (d?: string | null) => (d ? new Date(d.length === 10 ? d + "T00:00:00" : d).toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" }) : "–"),
  dateTime: (d?: string | null) =>
    d ? new Date(d).toLocaleString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" }) : "–",
  clock: (d?: string | null) => (d ? new Date(d).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" }) : "–"),
  type: (t?: string | null) => (t ? t.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase()) : "–"),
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
