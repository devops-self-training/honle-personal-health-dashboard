export const fmt = {
  int: (v?: number | null) => (v == null ? "–" : Math.round(v).toLocaleString()),
  num: (v?: number | null, digits = 1) => (v == null ? "–" : v.toFixed(digits)),
  km: (m?: number | null) => (m == null ? "–" : `${(m / 1000).toFixed(m >= 100000 ? 0 : 1)} km`),
  duration: (s?: number | null) => {
    if (s == null) return "–";
    const h = Math.floor(s / 3600);
    const m = Math.round((s % 3600) / 60);
    return h ? `${h}h ${String(m).padStart(2, "0")}m` : `${m}m`;
  },
  pace: (minPerKm?: number | null) => {
    if (!minPerKm || !isFinite(minPerKm)) return "–";
    const m = Math.floor(minPerKm);
    const s = Math.round((minPerKm - m) * 60);
    return `${m}:${String(s).padStart(2, "0")} /km`;
  },
  date: (d?: string | null) => (d ? new Date(d.length === 10 ? d + "T00:00:00" : d).toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" }) : "–"),
  dateTime: (d?: string | null) =>
    d ? new Date(d).toLocaleString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" }) : "–",
  clock: (d?: string | null) => (d ? new Date(d).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" }) : "–"),
  type: (t?: string | null) => (t ? t.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase()) : "–"),
};

export function isoDaysAgo(days: number): string {
  const d = new Date();
  d.setDate(d.getDate() - days);
  return d.toISOString().slice(0, 10);
}
