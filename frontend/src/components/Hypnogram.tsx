import { useLayoutEffect, useRef, useState, type KeyboardEvent, type PointerEvent } from "react";
import { fmt } from "../lib/format";
import { STAGES, stageColor } from "../lib/sleep";
import { chartColors, useDark } from "../lib/theme";
import type { SleepStage, StageSpan } from "../lib/types";

/** Lanes from top to bottom: lighter sleep sits higher, as on most hypnograms. */
const LANES: SleepStage[] = ["awake", "rem", "light", "deep"];
const NAMES: Record<SleepStage, string> = { awake: "Awake", rem: "REM", light: "Light", deep: "Deep" };
const GUTTER = 56;
const AXIS = 26;
const BAR = 14;
const STEP_MS = 5 * 60_000;

function useWidth() {
  const ref = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0);
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    // Measure now, so the first paint already has the chart; the observer follows later resizes.
    setWidth(Math.floor(el.getBoundingClientRect().width));
    const ro = new ResizeObserver(([entry]) => setWidth(Math.floor(entry.contentRect.width)));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  return { ref, width };
}

const ms = (iso: string) => new Date(iso).getTime();
const clock = (t: number) => fmt.clock(new Date(t).toISOString());
/** Short hour label for the axis: "3 AM" or "03", as the locale writes hours. */
const hourLabel = (t: number) => new Date(t).toLocaleTimeString(undefined, { hour: "numeric" });

function describeMoment(at: number | null, span: StageSpan | null): string {
  if (at == null) return "Point at the night, or focus it and use the arrow keys, to read one moment.";
  if (!span) return `${clock(at)}: no stage recorded.`;
  const what = span.stage === "awake" ? "awake" : `${NAMES[span.stage].toLowerCase()} sleep`;
  const [a, b] = [ms(span.start), ms(span.end)];
  return `${clock(at)}: ${what}, from ${clock(a)} to ${clock(b)} (${fmt.duration((b - a) / 1000)}).`;
}

/** The night's stages over time. Move a pointer across it, or focus it and use the arrow keys, to read one moment. */
export function Hypnogram({ stages }: Readonly<{ stages: StageSpan[] }>) {
  const { ref, width } = useWidth();
  const sleep = chartColors(useDark()).sleep;
  const [at, setAt] = useState<number | null>(null);

  const t0 = ms(stages[0].start);
  const t1 = ms(stages[stages.length - 1].end);
  const narrow = width < 520;
  const lane = narrow ? 30 : 38;
  const height = lane * LANES.length + AXIS;
  const plot = Math.max(1, width - GUTTER - 8);
  const x = (t: number) => GUTTER + ((t - t0) / (t1 - t0)) * plot;
  const y = (s: SleepStage) => LANES.indexOf(s) * lane + lane / 2;

  // A tick per hour; every second or third one when hours get too close for their labels.
  const hourPx = (3_600_000 / (t1 - t0)) * plot;
  let every = 1;
  if (hourPx < 22) every = 3;
  else if (hourPx < 44) every = 2;
  const ticks: number[] = [];
  const first = new Date(t0);
  first.setMinutes(0, 0, 0);
  for (let t = first.getTime() + 3_600_000; t < t1; t += 3_600_000) {
    // Leave out a label that would run past the right edge.
    if (new Date(t).getHours() % every === 0 && x(t) < GUTTER + plot - 16) ticks.push(t);
  }

  const span = at == null ? null : stages.find((s) => ms(s.start) <= at && at < ms(s.end)) ?? null;
  const reading = describeMoment(at, span);

  function onPointer(e: PointerEvent<SVGSVGElement>) {
    const box = e.currentTarget.getBoundingClientRect();
    const px = e.clientX - box.left - GUTTER;
    setAt(px < 0 ? null : Math.min(t1 - 1, Math.max(t0, t0 + (px / plot) * (t1 - t0))));
  }

  function onKey(e: KeyboardEvent<HTMLDivElement>) {
    const moves: Record<string, (t: number) => number> = {
      ArrowRight: (t) => t + STEP_MS,
      ArrowLeft: (t) => t - STEP_MS,
      Home: () => t0,
      End: () => t1 - 1,
    };
    const move = moves[e.key];
    if (!move) return;
    e.preventDefault();
    setAt((t) => Math.min(t1 - 1, Math.max(t0, move(t ?? t0 - STEP_MS))));
  }

  return (
    <div className="hypnogram">
      <div
        ref={ref}
        className="hypnogram-plot"
        tabIndex={0}
        role="slider"
        aria-label={`Sleep stages from ${clock(t0)} to ${clock(t1)}. Use the left and right arrow keys to move through the night in 5-minute steps.`}
        aria-valuemin={t0}
        aria-valuemax={t1}
        aria-valuenow={at ?? t0}
        aria-valuetext={reading}
        onKeyDown={onKey}
        onBlur={() => setAt(null)}
      >
        {width > 0 && (
          <svg width={width} height={height} onPointerMove={onPointer} onPointerLeave={() => setAt(null)} aria-hidden="true">
            {LANES.map((s) => (
              <g key={s}>
                <line className="hypnogram-lane" x1={GUTTER} x2={GUTTER + plot} y1={y(s)} y2={y(s)} />
                <text className="hypnogram-label" x={GUTTER - 10} y={y(s)} textAnchor="end" dominantBaseline="central">
                  {NAMES[s]}
                </text>
              </g>
            ))}
            {ticks.map((t) => (
              <g key={t}>
                <line className="hypnogram-tick" x1={x(t)} x2={x(t)} y1={0} y2={height - AXIS} />
                <text className="hypnogram-label" x={x(t)} y={height - 8} textAnchor="middle">
                  {hourLabel(t)}
                </text>
              </g>
            ))}
            {stages.slice(1).map((s, i) => {
              const prev = stages[i];
              if (Math.abs(ms(s.start) - ms(prev.end)) > 60_000) return null;
              return <line key={`c${s.start}`} className="hypnogram-step" x1={x(ms(s.start))} x2={x(ms(s.start))} y1={y(prev.stage)} y2={y(s.stage)} />;
            })}
            {stages.map((s) => (
              <rect
                key={s.start}
                x={x(ms(s.start))}
                y={y(s.stage) - BAR / 2}
                width={Math.max(2, x(ms(s.end)) - x(ms(s.start)))}
                height={BAR}
                rx={4}
                fill={stageColor(sleep, s.stage)}
                opacity={span && span !== s ? 0.45 : 1}
              />
            ))}
            {at != null && <line className="hypnogram-cursor" x1={x(at)} x2={x(at)} y1={0} y2={height - AXIS} />}
          </svg>
        )}
      </div>
      <p className="hypnogram-reading" aria-live="polite">
        {reading}
      </p>
      <ul className="stage-key" aria-hidden="true">
        {STAGES.map((s) => (
          <li key={s.key}>
            <i style={{ background: stageColor(sleep, s.key) }} />
            {s.name}
          </li>
        ))}
      </ul>
    </div>
  );
}
