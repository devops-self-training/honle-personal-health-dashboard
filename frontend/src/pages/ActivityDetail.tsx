import { Link, useLocation, useParams } from "react-router";
import { Card, State } from "../components/Card";
import { Chart, axisStyle, describe } from "../components/Chart";
import { ActivityReviews } from "../components/ActivityReviews";
import { CopyForClaude } from "../components/CopyForClaude";
import { StatTile } from "../components/StatTile";
import { PaceChart } from "../components/charts/PaceChart";
import { RouteMap } from "../components/charts/RouteMap";
import { fmt } from "../lib/format";
import { t } from "../lib/i18n";
import type { Activity } from "../lib/types";
import { useApi } from "../lib/useApi";
import { useTitle } from "../lib/useTitle";

type Sample = { t: number; lat: number | null; lon: number | null; hr: number | null; speed: number | null; alt: number | null; cad: number | null };
type Detail = Activity & { samples: Sample[]; zones: { zone: string; from_bpm: number; to_bpm: number; seconds: number }[] };

const ZONE_COLORS = ["#9aa5b1", "#4aa8ff", "#4cd4a0", "#f5a742", "#ef4f4f"];

export function ActivityDetail() {
  const { id } = useParams();
  // The list this activity was opened from, with its filters. Absent when the page is opened directly.
  const from = (useLocation().state as { from?: string } | null)?.from ?? "/activities";
  const { data: a, state } = useApi<Detail>(`/api/activities/${id}`);
  useTitle(a ? a.name || fmt.type(a.activity_type) : t("training.detail.activity"));
  if (!a) return <State {...state} cards={4} />;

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
          <Link to={from} className="muted small">
            ← {from.startsWith("/activities") ? t("training.detail.backActivities") : from.startsWith("/calendar") ? t("training.detail.backCalendar") : t("training.detail.backDashboard")}
          </Link>
          <h1>{a.name || fmt.type(a.activity_type)}</h1>
          <div className="muted">
            {fmt.type(a.activity_type)} · {fmt.dateTime(a.start_local)} · {t("training.detail.source", { source: a.source.toUpperCase() })}
          </div>
        </div>
        <CopyForClaude path={`/api/claude/activity/${a.id}`} />
      </div>
      <div className="tiles">
        <StatTile label={t("training.detail.distance")} value={fmt.km(a.distance_m)} />
        <StatTile label={t("training.detail.time")} value={fmt.duration(a.duration_s)} />
        <StatTile label={t("training.detail.pace")} value={fmt.pace(a.pace_min_per_km)} />
        <StatTile label={t("training.detail.avgMaxHr")} value={`${fmt.int(a.avg_hr)} / ${fmt.int(a.max_hr)}`} />
        <StatTile label={t("training.detail.ascent")} value={a.elevation_gain_m != null ? `${fmt.int(a.elevation_gain_m)} m` : "–"} />
        <StatTile label={t("training.detail.calories")} value={fmt.int(a.calories)} />
      </div>
      {coords.length > 1 && (
        <Card title={t("training.detail.route")}>
          <RouteMap coords={coords} />
        </Card>
      )}
      <div className="grid-2">
        {hasSpeed && <PaceChart samples={a.samples} distanceM={a.distance_m} activityType={a.activity_type} avgSpeedMps={a.avg_speed_mps} />}
        {hasHr && (
          <Card title={t("training.detail.heartRate")}>
            <Chart
              label={t("training.detail.hrLabel", { avg: fmt.int(a.avg_hr), max: fmt.int(a.max_hr) })}
              option={(c) => ({
                xAxis: { type: "value", name: "min", nameTextStyle: { color: c.muted }, ...axisStyle(c), splitLine: { show: false } },
                yAxis: { type: "value", name: "bpm", scale: true, nameTextStyle: { color: c.muted }, ...axisStyle(c) },
                series: [{ name: t("training.detail.hrSeries"), type: "line", showSymbol: false, color: c.series[1], data: a.samples.map((s) => [minutes(s.t), s.hr]) }],
              })}
            />
          </Card>
        )}
        {hasAlt && (
          <Card title={t("training.detail.elevation")}>
            <Chart
              label={t("training.detail.elevLabel", { summary: describe(t("training.detail.metres"), a.samples.map((s) => s.alt)) })}
              option={(c) => ({
                xAxis: { type: "value", name: "min", nameTextStyle: { color: c.muted }, ...axisStyle(c), splitLine: { show: false } },
                yAxis: { type: "value", name: "m", scale: true, nameTextStyle: { color: c.muted }, ...axisStyle(c) },
                series: [{ name: t("training.detail.elevation"), type: "line", showSymbol: false, areaStyle: { opacity: 0.15 }, data: a.samples.map((s) => [minutes(s.t), s.alt]) }],
              })}
            />
          </Card>
        )}
        {zoneTotal > 0 && (
          <Card title={t("training.detail.zones")}>
            <div className="zones">
              {a.zones.map((z, i) => (
                <div key={z.zone} className="zone-row">
                  <span className="zone-name">
                    {z.zone} <span className="muted small">{z.from_bpm}–{i === 4 ? t("training.detail.zoneMax") : z.to_bpm}</span>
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
