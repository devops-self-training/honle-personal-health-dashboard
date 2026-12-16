import { useState } from "react";
import { Card, State } from "../components/Card";
import { RangePicker } from "../components/RangePicker";
import { CalendarHeatmap } from "../components/charts/CalendarHeatmap";
import { HrHeatmap } from "../components/charts/HrHeatmap";
import { RouteHeatmap } from "../components/charts/RouteHeatmap";
import { qs } from "../lib/api";
import { fmt, isoDaysAgo } from "../lib/format";
import { useApi } from "../lib/useApi";

const METRICS: Record<string, string> = {
  distance: "km",
  duration: "hours",
  count: "activities",
  steps: "steps",
  sleep_score: "sleep score",
  sleep_hours: "hours slept",
  resting_hr: "bpm resting",
  stress: "avg stress",
};

export function Heatmaps() {
  const [routeDays, setRouteDays] = useState(3650);
  const [routeType, setRouteType] = useState("");
  const routes = useApi<{ points: [number, number, number][]; types: string[]; truncated: boolean }>(
    `/api/heatmap/routes${qs({ type: routeType, from: isoDaysAgo(routeDays) })}`,
  );

  const [metric, setMetric] = useState("distance");
  const [year, setYear] = useState(new Date().getFullYear());
  const cal = useApi<{ data: [string, number][]; years: number[] }>(`/api/heatmap/calendar${qs({ metric, year })}`);

  const [hrDays, setHrDays] = useState(90);
  const hr = useApi<{ cells: [number, number, number][] }>(`/api/heatmap/hr?from=${isoDaysAgo(hrDays)}`);

  return (
    <>
      <div className="page-head">
        <h1>Heatmaps</h1>
      </div>

      <Card
        title="Where you go"
        actions={
          <div className="controls">
            <select value={routeType} onChange={(e) => setRouteType(e.target.value)} aria-label="Activity type">
              <option value="">All types</option>
              {routes.data?.types.map((t) => (
                <option key={t} value={t}>
                  {fmt.type(t)}
                </option>
              ))}
            </select>
            <RangePicker days={routeDays} onChange={setRouteDays} />
          </div>
        }
      >
        <State loading={routes.loading && !routes.data} error={routes.error} empty={routes.data?.points.length === 0} />
        {routes.data && routes.data.points.length > 0 && <RouteHeatmap points={routes.data.points} />}
        {routes.data?.truncated && <p className="muted small">Showing the first 250,000 map cells. Narrow the range or type for full detail.</p>}
      </Card>

      <Card
        title="Calendar"
        actions={
          <div className="controls">
            <select value={metric} onChange={(e) => setMetric(e.target.value)} aria-label="Metric">
              {Object.keys(METRICS).map((m) => (
                <option key={m} value={m}>
                  {fmt.type(m)}
                </option>
              ))}
            </select>
            <select value={year} onChange={(e) => setYear(+e.target.value)} aria-label="Year">
              {(cal.data?.years ?? [year]).map((y) => (
                <option key={y} value={y}>
                  {y}
                </option>
              ))}
            </select>
          </div>
        }
      >
        <State loading={cal.loading && !cal.data} error={cal.error} />
        {cal.data && <CalendarHeatmap year={year} data={cal.data.data} unit={METRICS[metric]} />}
      </Card>

      <Card title="Heart rate by weekday and hour" actions={<RangePicker days={hrDays} onChange={setHrDays} />}>
        <p className="muted small">Average all-day heart rate from your watch, by local time.</p>
        <State loading={hr.loading && !hr.data} error={hr.error} empty={hr.data?.cells.length === 0} />
        {hr.data && hr.data.cells.length > 0 && <HrHeatmap cells={hr.data.cells} />}
      </Card>
    </>
  );
}
