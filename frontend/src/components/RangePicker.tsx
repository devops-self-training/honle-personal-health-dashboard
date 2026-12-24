import { RANGES, type Range } from "../lib/ranges";

export function RangePicker({ days, onChange, ranges = RANGES }: { days: number; onChange: (d: number) => void; ranges?: Range[] }) {
  return (
    <div className="seg" role="group" aria-label="Date range">
      {ranges.map((r) => (
        <button key={r.days} className={r.days === days ? "on" : ""} aria-pressed={r.days === days} title={r.name} onClick={() => onChange(r.days)}>
          {r.label}
        </button>
      ))}
    </div>
  );
}
