import type { KeyboardEvent, PointerEvent } from "react";
import { SLEEP, STEPS, battery, heart, moment } from "./day";

export const LANES = [
  { key: "sleep", name: "Sleep" },
  { key: "move", name: "Activity" },
  { key: "heart", name: "Heart rate" },
  { key: "battery", name: "Body Battery" },
] as const;

const [W, GUTTER, LANE, GAP] = [960, 108, 44, 14];
const PLOT = W - GUTTER - 8;
const H = LANES.length * (LANE + GAP) + 18;
const x = (h: number) => GUTTER + (h / 24) * PLOT;
const top = (i: number) => i * (LANE + GAP);

function line(i: number, f: (t: number) => number, lo: number, hi: number) {
  return Array.from({ length: 193 }, (_, k) => {
    const t = (k / 192) * 24;
    return `${k ? "L" : "M"}${x(t).toFixed(1)} ${(top(i) + LANE - ((f(t) - lo) / (hi - lo)) * LANE).toFixed(1)}`;
  }).join(" ");
}
const HEART_PATH = line(2, heart, 40, 160);
const BATTERY_PATH = line(3, battery, 0, 100);
const MAX_STEPS = Math.max(...STEPS);

function anchor(t: number) {
  if (t === 0) return "start";
  return t === 24 ? "end" : "middle";
}

/**
 * One illustrative day, lane by lane. Moving a pointer across it, or the arrow keys once it has focus,
 * sets `at`, the hour the readout beside the headline shows.
 */
export function DayArt({ at, onAt }: Readonly<{ at: number; onAt: (h: number) => void }>) {
  const clamp = (h: number) => Math.min(23.99, Math.max(0, h));

  function onPointer(e: PointerEvent<SVGSVGElement>) {
    const box = e.currentTarget.getBoundingClientRect();
    const vx = ((e.clientX - box.left) / box.width) * W;
    if (vx >= GUTTER) onAt(clamp(((vx - GUTTER) / PLOT) * 24));
  }

  function onKey(e: KeyboardEvent<HTMLElement>) {
    const step = e.shiftKey ? 1 : 0.25;
    const moves: Record<string, number> = { ArrowRight: at + step, ArrowLeft: at - step, Home: 0, End: 23.99 };
    if (!(e.key in moves)) return;
    e.preventDefault();
    onAt(clamp(moves[e.key]));
  }

  const m = moment(at);
  return (
    <figure className="day-art">
      <div
        className="day-plot"
        tabIndex={0}
        role="slider"
        aria-label="An illustrative day of data. Use the left and right arrow keys to move through it in 15-minute steps."
        aria-valuemin={0}
        aria-valuemax={24}
        aria-valuenow={Math.round(at * 100) / 100}
        aria-valuetext={`${m.time}: ${m.sleep}. ${m.activity}. Heart rate ${m.heart} bpm. Body Battery ${m.battery}.`}
        onKeyDown={onKey}
      >
        <svg viewBox={`0 0 ${W} ${H}`} onPointerMove={onPointer} aria-hidden="true">
          {LANES.map((l, i) => (
            <g key={l.key}>
              <rect className="da-track" x={GUTTER} y={top(i)} width={PLOT} height={LANE} rx={8} />
              <text className="da-label" x={GUTTER - 14} y={top(i) + LANE / 2} textAnchor="end" dominantBaseline="central">
                {l.name}
              </text>
            </g>
          ))}
          {[0, 6, 12, 18, 24].map((t) => (
            <text key={t} className="da-label" x={x(t)} y={H - 2} textAnchor={anchor(t)}>
              {String(t % 24).padStart(2, "0")}:00
            </text>
          ))}
          <g className="da-draw">
            {SLEEP.map(([stage, a, b]) => (
              <rect key={a} className={`da-${stage}`} x={x(a)} y={top(0) + 8} width={Math.max(2, x(b) - x(a) - 1)} height={LANE - 16} rx={4} />
            ))}
            {STEPS.map((n, hr) => {
              if (!n) return null;
              const bar = (n / MAX_STEPS) * (LANE - 10);
              return <rect key={hr} className="da-steps" x={x(hr) + 3} y={top(1) + LANE - 4 - bar} width={PLOT / 24 - 6} height={bar} rx={2} />;
            })}
            <path className="da-heart" d={HEART_PATH} />
            <path className="da-battery" d={BATTERY_PATH} />
          </g>
          <line className="da-cursor" x1={x(at)} x2={x(at)} y1={-6} y2={H - 22} />
          <circle className="da-dot da-dot-heart" cx={x(at)} cy={top(2) + LANE - ((heart(at) - 40) / 120) * LANE} r={4.5} />
          <circle className="da-dot da-dot-battery" cx={x(at)} cy={top(3) + LANE - (battery(at) / 100) * LANE} r={4.5} />
        </svg>
      </div>
      <figcaption>An illustrative day. Move across it to read any moment.</figcaption>
    </figure>
  );
}

/** The moment `at`, as the app would describe it. */
export function Readout({ at }: Readonly<{ at: number }>) {
  const m = moment(at);
  const rows: [string, string][] = [
    ["sleep", m.sleep],
    ["move", m.activity],
    ["heart", `${m.heart} bpm`],
    ["battery", `${m.battery} of 100`],
  ];
  return (
    <aside className="lp-readout" aria-hidden="true">
      <p className="lp-readout-time">{m.time}</p>
      <dl>
        {rows.map(([key, value], i) => (
          <div key={key} className={`lp-readout-${key}`}>
            <dt>{LANES[i].name}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>
    </aside>
  );
}
