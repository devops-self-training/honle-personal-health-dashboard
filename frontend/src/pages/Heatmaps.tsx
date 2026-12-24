import { useEffect } from "react";
import { Card, State } from "../components/Card";
import { RangePicker } from "../components/RangePicker";
import { CalendarHeatmap } from "../components/charts/CalendarHeatmap";
import { HrHeatmap } from "../components/charts/HrHeatmap";
import { RouteHeatmap } from "../components/charts/RouteHeatmap";
import { qs } from "../lib/api";
import { fmt, isoDaysAgo } from "../lib/format";
import { isRange } from "../lib/ranges";
import { useApi } from "../lib/useApi";
import { useQuery } from "../lib/useQuery";
import { useTitle } from "../lib/useTitle";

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
  useTitle("Heatmaps");
  const { params, update, int } = useQuery();
  const routeDays = int("route_days", 3650, isRange());
  const routeType = params.get("route_type") ?? "";
  const routes = useApi<{ points: [number, number, number][]; types: string[]; truncated: boolean }>(
    `/api/heatmap/routes${qs({ type: routeType, from: isoDaysAgo(routeDays) })}`,
  );

  const wanted = params.get("metric") ?? "";
  const metric = Object.keys(METRICS).includes(wanted) ? wanted : "distance";
  const thisYear = new Date().getFullYear();
  const year = int("year", thisYear, (y) => y >= 2000 && y <= thisYear);
  const cal = useApi<{ data: [string, number][]; years: number[] }>(`/api/heatmap/calendar${qs({ metric, year })}`);

  const hrDays = int("hr_days", 90, isRange());
  const hr = useApi<{ cells: [number, number, number][] }>(`/api/heatmap/hr?from=${isoDaysAgo(hrDays)}`);

  const badType = routes.fresh && !!routes.data && !!routeType && !routes.data.types.includes(routeType);
  useEffect(() => {
    if (badType) update({ route_type: null });
  });
  const years = [...new Set([...(cal.data?.years ?? []), year])].sort((a, b) => b - a);

  return (
    <>
      <div className="page-head">
        <h1>Heatmaps</h1>
      </div>

      <Card
        title="Where you go"
        actions={
          <div className="controls">
            <select value={routeType} onChange={(e) => update({ route_type: e.target.value })} aria-label="Activity type">
              <option value="">All types</option>
              {routes.data?.types.map((t) => (
                <option key={t} value={t}>
                  {fmt.type(t)}
                </option>
              ))}
            </select>
            <RangePicker days={routeDays} onChange={(d) => update({ route_days: d })} />
          </div>
        }
      >
        <State {...routes.state} empty={routes.data?.points.length === 0} />
        {routes.data && routes.data.points.length > 0 && <RouteHeatmap points={routes.data.points} />}
        {routes.data?.truncated && <p className="muted small">Showing the first 250,000 map cells. Narrow the range or type for full detail.</p>}
      </Card>

      <Card
        title="Calendar"
        actions={
          <div className="controls">
            <select value={metric} onChange={(e) => update({ metric: e.target.value })} aria-label="Metric">
              {Object.keys(METRICS).map((m) => (
                <option key={m} value={m}>
                  {fmt.type(m)}
                </option>
              ))}
            </select>
            <select value={year} onChange={(e) => update({ year: e.target.value })} aria-label="Year">
              {years.map((y) => (
                <option key={y} value={y}>
                  {y}
                </option>
              ))}
            </select>
          </div>
        }
      >
        <State {...cal.state} />
        {/* Values of the previous metric or year must not show under the new unit. */}
        <div style={{ minHeight: 200 }}>{cal.fresh && cal.data && <CalendarHeatmap year={year} data={cal.data.data} unit={METRICS[metric]} />}</div>
      </Card>

      <Card title="Heart rate by weekday and hour" actions={<RangePicker days={hrDays} onChange={(d) => update({ hr_days: d })} />}>
        <p className="muted small">Average all-day heart rate from your watch, by local time.</p>
        <State {...hr.state} empty={hr.data?.cells.length === 0} />
        {hr.data && hr.data.cells.length > 0 && <HrHeatmap cells={hr.data.cells} />}
      </Card>
    </>
  );
}
