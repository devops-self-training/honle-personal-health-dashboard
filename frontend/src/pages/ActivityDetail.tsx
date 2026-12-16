import { Link, useParams } from "react-router-dom";
import { Card, State } from "../components/Card";
import { Chart, axisStyle } from "../components/Chart";
import { ActivityReviews } from "../components/ActivityReviews";
import { CopyForClaude } from "../components/CopyForClaude";
import { StatTile } from "../components/StatTile";
import { RouteMap } from "../components/charts/RouteMap";
import { fmt } from "../lib/format";
import type { Activity } from "../lib/types";
import { useApi } from "../lib/useApi";

type Sample = { t: number; lat: number | null; lon: number | null; hr: number | null; speed: number | null; alt: number | null; cad: number | null };
type Detail = Activity & { samples: Sample[]; zones: { zone: string; from_bpm: number; to_bpm: number; seconds: number }[] };

const ZONE_COLORS = ["#9aa5b1", "#4aa8ff", "#4cd4a0", "#f5a742", "#ef4f4f"];

export function ActivityDetail() {
  const { id } = useParams();
  const { data: a, error, loading } = useApi<Detail>(`/api/activities/${id}`);
  if (!a) return <State loading={loading} error={error} />;

  const coords = a.samples.filter((s) => s.lat != null && s.lon != null).map((s) => [s.lon!, s.lat!] as [number, number]);
  const minutes = (t: number) => +(t / 60).toFixed(2);
  const hasHr = a.samples.some((s) => s.hr != null);
  const hasAlt = a.samples.some((s) => s.alt != null);
  const hasSpeed = a.samples.some((s) => s.speed);
  const zoneTotal = a.zones.reduce((n, z) => n + z.seconds, 0);

  return (
    <>
      <div className="page-head">
        <div>
          <Link to="/activities" className="muted small">
            ← Activities
          </Link>
          <h1>{a.name || fmt.type(a.activity_type)}</h1>
          <div className="muted">
            {fmt.type(a.activity_type)} · {fmt.dateTime(a.start_local)} · source {a.source.toUpperCase()}
          </div>
        </div>
        <CopyForClaude path={`/api/claude/activity/${a.id}`} />
      </div>
      <div className="tiles">
        <StatTile label="Distance" value={fmt.km(a.distance_m)} />
        <StatTile label="Time" value={fmt.duration(a.duration_s)} />
        <StatTile label="Pace" value={fmt.pace(a.pace_min_per_km)} />
        <StatTile label="Avg / max HR" value={`${fmt.int(a.avg_hr)} / ${fmt.int(a.max_hr)}`} />
        <StatTile label="Ascent" value={a.elevation_gain_m != null ? `${fmt.int(a.elevation_gain_m)} m` : "–"} />
        <StatTile label="Calories" value={fmt.int(a.calories)} />
      </div>
      {coords.length > 1 && (
        <Card title="Route">
          <RouteMap coords={coords} />
        </Card>
      )}
      <div className="grid-2">
        {(hasHr || hasSpeed) && (
          <Card title="Heart rate and pace">
            <Chart
              option={(c) => ({
                legend: { top: 0, textStyle: { color: c.muted } },
                grid: { left: 44, right: 52, top: 32, bottom: 28 },
                xAxis: { type: "value", name: "min", nameTextStyle: { color: c.muted }, ...axisStyle(c), splitLine: { show: false } },
                yAxis: [
                  { type: "value", name: "bpm", scale: true, nameTextStyle: { color: c.muted }, ...axisStyle(c) },
                  { type: "value", name: "km/h", scale: true, nameTextStyle: { color: c.muted }, ...axisStyle(c), splitLine: { show: false } },
                ],
                series: [
                  { name: "HR", type: "line", showSymbol: false, data: a.samples.map((s) => [minutes(s.t), s.hr]) },
                  { name: "Speed", type: "line", yAxisIndex: 1, showSymbol: false, data: a.samples.map((s) => [minutes(s.t), s.speed != null ? +(s.speed * 3.6).toFixed(1) : null]) },
                ],
              })}
            />
          </Card>
        )}
        {hasAlt && (
          <Card title="Elevation">
            <Chart
              option={(c) => ({
                xAxis: { type: "value", name: "min", nameTextStyle: { color: c.muted }, ...axisStyle(c), splitLine: { show: false } },
                yAxis: { type: "value", name: "m", scale: true, nameTextStyle: { color: c.muted }, ...axisStyle(c) },
                series: [{ name: "Elevation", type: "line", showSymbol: false, areaStyle: { opacity: 0.15 }, data: a.samples.map((s) => [minutes(s.t), s.alt]) }],
              })}
            />
          </Card>
        )}
        {zoneTotal > 0 && (
          <Card title="Time in heart-rate zones">
            <div className="zones">
              {a.zones.map((z, i) => (
                <div key={z.zone} className="zone-row">
                  <span className="zone-name">
                    {z.zone} <span className="muted small">{z.from_bpm}–{i === 4 ? "max" : z.to_bpm}</span>
                  </span>
                  <span className="zone-bar">
                    <span style={{ width: `${(100 * z.seconds) / zoneTotal}%`, background: ZONE_COLORS[i] }} />
                  </span>
                  <span className="num">{fmt.duration(z.seconds)}</span>
                </div>
              ))}
            </div>
          </Card>
        )}
      </div>
      <ActivityReviews activityId={a.id} />
    </>
  );
}
