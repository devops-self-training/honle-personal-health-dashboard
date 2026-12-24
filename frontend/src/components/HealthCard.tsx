import type { ReactNode } from "react";
import { fmt, isoDaysAgo } from "../lib/format";
import type { Dashboard, Tile } from "../lib/types";
import { useApi } from "../lib/useApi";

/** When a reading is from: nothing for today, so only older values carry a date. */
function asOf(date?: string | null): string | undefined {
  if (!date || date >= isoDaysAgo(0)) return undefined;
  return date === isoDaysAgo(1) ? "Yesterday" : fmt.date(date);
}

type RingProps = { label: string; value: string; unit?: string; share: number | null; color: string; note?: string };

/** One progress ring. `share` is the filled part (0–1), or null when there is no reading. */
function Ring({ label, value, unit, share, color, note }: RingProps) {
  const filled = share == null ? 0 : 100 * Math.min(1, Math.max(0, share));
  return (
    <li className="ring">
      <div className="ring-dial">
        <svg viewBox="0 0 120 120" aria-hidden="true">
          <circle className="ring-track" cx="60" cy="60" r="55" />
          {filled > 0 && <circle className="ring-fill" cx="60" cy="60" r="55" pathLength={100} strokeDasharray={`${filled} 100`} style={{ stroke: color }} />}
        </svg>
        <span className="ring-value">
          <b>{value}</b> {unit && <small>{unit}</small>}
        </span>
      </div>
      <span className="ring-label">{label}</span>
      {note && <span className="ring-note">{note}</span>}
    </li>
  );
}

function Vital({ label, icon, color, children, date }: { label: string; icon: ReactNode; color: string; children: ReactNode; date?: string | null }) {
  const note = asOf(date);
  return (
    <li title={note ? `${label}, ${note}` : label}>
      <span style={{ color }} aria-hidden="true">
        {icon}
      </span>
      <span className="sr-only">{label}: </span>
      {children}
      {note && note !== "Yesterday" && <small className="muted">{note}</small>}
    </li>
  );
}

const HEART = "M12 21C5 15.5 2 12 2 8.2 2 5.3 4.3 3 7.1 3 9 3 10.9 4 12 5.7 13.1 4 15 3 16.9 3 19.7 3 22 5.3 22 8.2 22 12 19 15.5 12 21Z";
const icon = (path: ReactNode) => (
  <svg viewBox="0 0 24 24" width="24" height="24" fill="currentColor">
    {path}
  </svg>
);
const line = { fill: "none", stroke: "var(--popup)", strokeWidth: 1.8, strokeLinecap: "round", strokeLinejoin: "round" } as const;
const ICONS = {
  pulse: icon(
    <>
      <path d={HEART} />
      <path d="M4 11h4l2-3.5 3 6 1.8-2.5H20" {...line} />
    </>,
  ),
  battery: icon(<path d="M9 2h6v2h2a1 1 0 0 1 1 1v16a1 1 0 0 1-1 1H7a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1h2Z" />),
  sleep: icon(<path d="M3 13h6v1.8L5.6 19H9v2H3v-1.8L6.4 15H3Zm8-5h5v1.7L13.4 13H16v2h-5v-1.7L13.6 10H11Zm6-6h5v1.7L19.4 7H22v2h-5V7.3L19.6 4H17Z" />),
  hrv: icon(
    <>
      <path d={HEART} />
      <path d="m13 6-3.5 5h4L11 16" {...line} />
    </>,
  ),
  lungs: icon(<path d="M11 3h2v7l2 1.5V8.5C15 7 16 6 17 6c3 1 5 6.5 5 11 0 2.5-1 4-3 4-2.5 0-4-1.5-4-4v-3l-3-2-3 2v3c0 2.5-1.5 4-4 4-2 0-3-1.5-3-4C2 12.5 4 7 7 6c1 0 2 1 2 2.5v3L11 10Z" />),
};

/** Today at a glance: headline vitals and eight rings, each filled against a goal or a 0–100 scale. */
export function HealthCard({ tiles: t, goals }: { tiles: Dashboard["tiles"]; goals: Dashboard["goals"] }) {
  const { data: me } = useApi<{ username: string }>("/api/auth/me");
  const of = (tile: Tile, goal: number) => (tile.value == null || goal <= 0 ? null : tile.value / goal);
  const km = (m: number | null) => fmt.num(m == null ? null : m / 1000);
  const status = t.hrv_status.value as unknown as string | null;

  return (
    <section className="card health-card" aria-label="Health summary">
      <header>
        <h2>{me?.username ?? "Today"}</h2>
        <ul className="vitals">
          <Vital label="Resting heart rate" icon={ICONS.pulse} color="var(--ring-heart)" date={t.resting_hr.date}>
            {fmt.int(t.resting_hr.value)}
          </Vital>
          <Vital label="Body Battery" icon={ICONS.battery} color="var(--ring-sleep)" date={t.body_battery.date}>
            {fmt.int(t.body_battery.value)}
          </Vital>
          <Vital label="Sleep score" icon={ICONS.sleep} color="var(--ring-time)" date={t.sleep_score.date}>
            {fmt.int(t.sleep_score.value)}
          </Vital>
          <Vital label="VO₂ max" icon={ICONS.lungs} color="var(--ring-battery)" date={t.vo2max.date}>
            {fmt.num(t.vo2max.value)}
          </Vital>
          <Vital label="Heart rate variability" icon={ICONS.hrv} color="var(--ring-hrv)" date={t.hrv.date}>
            {fmt.int(t.hrv.value)} ms{status && t.hrv_status.date === t.hrv.date ? ` ${status.toLowerCase().replace(/_/g, " ")}` : ""}
          </Vital>
        </ul>
      </header>
      <ul className="rings">
        <Ring label="Steps" value={fmt.int(t.steps.value)} unit="steps" share={of(t.steps, goals.steps)} color="var(--ring-steps)" note={asOf(t.steps.date)} />
        <Ring label="Intensity, 7 days" value={fmt.int(t.week_intensity_min.value)} unit="min" share={of(t.week_intensity_min, goals.week_intensity_min)} color="var(--ring-intensity)" />
        <Ring label="Last run" value={km(t.last_run_m.value)} unit="km" share={of(t.last_run_m, goals.run_km * 1000)} color="var(--ring-run)" note={asOf(t.last_run_m.date)} />
        <Ring label="Sleep score" value={fmt.int(t.sleep_score.value)} share={of(t.sleep_score, 100)} color="var(--ring-sleep)" note={asOf(t.sleep_score.date)} />
        <Ring label="Body Battery" value={fmt.int(t.body_battery.value)} share={of(t.body_battery, 100)} color="var(--ring-battery)" note={asOf(t.body_battery.date)} />
        <Ring label="Stress" value={fmt.int(t.stress.value)} share={of(t.stress, 100)} color="var(--ring-stress)" note={asOf(t.stress.date)} />
        <Ring label="Distance, 7 days" value={km(t.week_distance_m.value)} unit="km" share={of(t.week_distance_m, goals.week_km * 1000)} color="var(--ring-week)" />
        <Ring label="Sleep time" value={fmt.duration(t.sleep_s.value)} share={of(t.sleep_s, goals.sleep_h * 3600)} color="var(--ring-time)" note={asOf(t.sleep_s.date)} />
      </ul>
    </section>
  );
}
