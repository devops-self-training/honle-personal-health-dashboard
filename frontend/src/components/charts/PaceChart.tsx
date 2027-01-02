import { useMemo, useState } from "react";
import { Card } from "../Card";
import { Chart, axisStyle } from "../Chart";
import { fmt } from "../../lib/format";
import { t } from "../../lib/i18n";

type Sample = { t: number; lat: number | null; lon: number | null; speed: number | null; alt: number | null; hr: number | null };
type Props = { samples: Sample[]; distanceM: number | null; activityType: string; avgSpeedMps: number | null };

/** Speeds below this (m/s) count as stopped: no pace is drawn there. */
const STOPPED_MPS = 0.5;
/** Rolling window used to smooth GPS speed noise, in seconds. */
const SMOOTH_S = 20;

const PACE_TYPES = /run|walk|hik|swim/;

function haversineM(lat1: number, lon1: number, lat2: number, lon2: number): number {
  const r = 6371000;
  const rad = Math.PI / 180;
  const dLat = (lat2 - lat1) * rad;
  const dLon = (lon2 - lon1) * rad;
  const h = Math.sin(dLat / 2) ** 2 + Math.cos(lat1 * rad) * Math.cos(lat2 * rad) * Math.sin(dLon / 2) ** 2;
  return 2 * r * Math.asin(Math.sqrt(h));
}

function paceLabel(minPerKm: number): string {
  return fmt.pace(minPerKm).replace(" /km", "");
}

type Point = { km: number; t: number; speed: number | null; alt: number | null; hr: number | null };
type Split = { km: number; lengthKm: number; seconds: number; speed: number; hr: number | null; elev: number | null };

/** Cumulative distance per sample (GPS first, speed × time as fallback), rescaled to the recorded total. */
function buildPoints(samples: Sample[], totalM: number | null): Point[] {
  const sorted = [...samples].sort((a, b) => a.t - b.t);
  const dist: number[] = [];
  let d = 0;
  sorted.forEach((s, i) => {
    const p = sorted[i - 1];
    if (p) {
      if (p.lat != null && p.lon != null && s.lat != null && s.lon != null) d += haversineM(p.lat, p.lon, s.lat, s.lon);
      else if (s.speed) d += s.speed * (s.t - p.t);
    }
    dist.push(d);
  });
  const scale = totalM && d > 0 ? totalM / d : 1;

  // Time-window smoothing of speed.
  let lo = 0;
  let sum = 0;
  let n = 0;
  return sorted.map((s, i) => {
    if (s.speed != null) {
      sum += s.speed;
      n++;
    }
    while (sorted[lo].t < s.t - SMOOTH_S) {
      if (sorted[lo].speed != null) {
        sum -= sorted[lo].speed!;
        n--;
      }
      lo++;
    }
    return { km: (dist[i] * scale) / 1000, t: s.t, speed: n ? sum / n : null, alt: s.alt, hr: s.hr };
  });
}

const mean = (v: number[]) => (v.length ? v.reduce((a, b) => a + b, 0) / v.length : null);
const climb = (from: Point, to: Point) => (to.alt != null && from.alt != null ? to.alt - from.alt : null);

function buildSplits(points: Point[]): Split[] {
  const splits: Split[] = [];
  let start = points[0];
  let hrs: number[] = [];
  for (const p of points) {
    if (p.hr != null) hrs.push(p.hr);
    const isLast = p === points[points.length - 1];
    if (p.km >= splits.length + 1 || (isLast && p.km - start.km > 0.05)) {
      const lengthKm = p.km - start.km;
      const seconds = p.t - start.t;
      splits.push({
        km: splits.length + 1,
        lengthKm,
        seconds,
        speed: seconds > 0 ? (lengthKm * 1000) / seconds : 0,
        hr: mean(hrs),
        elev: climb(start, p),
      });
      start = p;
      hrs = [];
    }
  }
  return splits;
}

/** Strava-style pace (or speed) chart over distance, with elevation backdrop and per-km splits. */
export function PaceChart({ samples, distanceM, activityType, avgSpeedMps }: Props) {
  const usePace = PACE_TYPES.test(activityType);
  const [view, setView] = useState<"chart" | "splits">("chart");
  const points = useMemo(() => buildPoints(samples, distanceM), [samples, distanceM]);
  const splits = useMemo(() => buildSplits(points), [points]);
  const hasAlt = points.some((p) => p.alt != null);

  const moving = points.map((p) => p.speed).filter((v): v is number => v != null && v >= STOPPED_MPS);
  const avgSpeed = avgSpeedMps || (moving.length ? moving.reduce((a, b) => a + b, 0) / moving.length : null);
  const toValue = (mps: number) => (usePace ? 1000 / mps / 60 : mps * 3.6);
  const fmtValue = (v: number) => (usePace ? `${paceLabel(v)} /km` : `${v.toFixed(1)} km/h`);

  // Clip the slow tail so a stop or GPS glitch does not flatten the line.
  const sortedSpeeds = [...moving].sort((a, b) => a - b);
  const slowSpeed = sortedSpeeds[Math.floor(sortedSpeeds.length * 0.03)] ?? STOPPED_MPS;
  const fastSpeed = sortedSpeeds[Math.ceil(sortedSpeeds.length * 0.995) - 1] ?? slowSpeed;
  const [axisMin, axisMax] = usePace ? [toValue(fastSpeed), toValue(slowSpeed)] : [toValue(slowSpeed), toValue(fastSpeed)];
  const pad = (axisMax - axisMin) * 0.08 || 0.5;

  const seg = (
    <div className="seg" role="group" aria-label={t("training.pace.view")}>
      <button className={view === "chart" ? "on" : ""} aria-pressed={view === "chart"} onClick={() => setView("chart")}>
        {t("training.pace.chart")}
      </button>
      <button className={view === "splits" ? "on" : ""} aria-pressed={view === "splits"} onClick={() => setView("splits")} disabled={!splits.length}>
        {t("training.pace.splits")}
      </button>
    </div>
  );

  const elevationName = t("training.pace.elevation");
  const fastestSplit = Math.max(...splits.map((s) => s.speed), 0);

  return (
    <Card title={usePace ? t("training.pace.pace") : t("training.pace.speed")} actions={seg}>
      {view === "chart" ? (
        <Chart
          height={280}
          label={`${usePace ? t("training.pace.labelPace") : t("training.pace.labelSpeed")}${avgSpeed ? t("training.pace.labelAvg", { value: fmtValue(toValue(avgSpeed)) }) : ""}${hasAlt ? t("training.pace.labelElev") : ""}${t("training.pace.labelEnd")}`}
          option={(c) => ({
            grid: { left: 52, right: hasAlt ? 44 : 16, top: 28, bottom: 28 },
            tooltip: {
              trigger: "axis",
              confine: true,
              formatter: (params: unknown) => {
                const list = params as { seriesName: string; value: [number, number | null] }[];
                const km = list[0]?.value[0];
                const lines = [`<b>${km?.toFixed(2)} km</b>`];
                for (const p of list) {
                  const v = p.value[1];
                  if (v == null) continue;
                  lines.push(p.seriesName === elevationName ? t("training.pace.elevTooltip", { value: Math.round(v) }) : `${p.seriesName} ${fmtValue(v)}`);
                }
                return lines.join("<br/>");
              },
            },
            xAxis: {
              type: "value",
              min: 0,
              max: +(points[points.length - 1]?.km ?? 0).toFixed(2),
              name: "km",
              nameTextStyle: { color: c.muted },
              ...axisStyle(c),
              splitLine: { show: false },
            },
            yAxis: [
              {
                type: "value",
                inverse: usePace,
                min: Math.max(0, axisMin - pad),
                max: axisMax + pad,
                nameTextStyle: { color: c.muted },
                ...axisStyle(c),
                axisLabel: { color: c.muted, formatter: (v: number) => (usePace ? paceLabel(v) : v.toFixed(0)) },
                name: usePace ? "/km" : "km/h",
              },
              ...(hasAlt ? [{ type: "value" as const, scale: true, show: false }] : []),
            ],
            series: [
              ...(hasAlt
                ? [
                    {
                      name: elevationName,
                      type: "line" as const,
                      yAxisIndex: 1,
                      showSymbol: false,
                      silent: true,
                      z: 1,
                      lineStyle: { width: 0 },
                      itemStyle: { color: c.muted },
                      areaStyle: { color: c.muted, opacity: 0.15 },
                      data: points.map((p) => [+p.km.toFixed(3), p.alt]),
                    },
                  ]
                : []),
              {
                name: usePace ? t("training.pace.pace") : t("training.pace.speed"),
                type: "line",
                showSymbol: false,
                z: 3,
                color: c.series[0],
                lineStyle: { width: 1.5 },
                areaStyle: { opacity: 0.12, origin: "start" },
                data: points.map((p) => [+p.km.toFixed(3), p.speed != null && p.speed >= STOPPED_MPS ? +toValue(Math.max(p.speed, slowSpeed)).toFixed(3) : null]),
                markLine: avgSpeed
                  ? {
                      symbol: "none",
                      silent: true,
                      lineStyle: { color: c.text, type: "dashed", opacity: 0.6 },
                      label: { color: c.muted, formatter: t("training.pace.avg", { value: fmtValue(toValue(avgSpeed)) }), position: "insideEndTop" },
                      data: [{ yAxis: +toValue(avgSpeed).toFixed(3) }],
                    }
                  : undefined,
              },
            ],
          })}
        />
      ) : (
        <div className="splits">
          <div className="split-row muted small">
            <span>{t("training.pace.km")}</span>
            <span>{usePace ? t("training.pace.pace") : t("training.pace.speed")}</span>
            <span />
            <span className="num">{t("training.pace.elev")}</span>
            <span className="num">{t("training.pace.hr")}</span>
          </div>
          {splits.map((s) => (
            <div key={s.km} className="split-row">
              <span>{s.lengthKm < 0.95 ? s.lengthKm.toFixed(2) : s.km}</span>
              <span className="num">{s.speed ? fmtValue(toValue(s.speed)) : "–"}</span>
              <span className="zone-bar">
                <span style={{ width: `${fastestSplit ? (100 * s.speed) / fastestSplit : 0}%`, background: "var(--accent)" }} />
              </span>
              <span className="num">{s.elev != null ? `${s.elev > 0 ? "+" : ""}${Math.round(s.elev)}` : "–"}</span>
              <span className="num">{fmt.int(s.hr)}</span>
            </div>
          ))}
        </div>
      )}
    </Card>
  );
}
