import { Link } from "react-router-dom";
import { Card, State } from "../components/Card";
import { RangePicker } from "../components/RangePicker";
import { CopyForClaude } from "../components/CopyForClaude";
import { HealthCard } from "../components/HealthCard";
import { TrendLine } from "../components/charts/TrendLine";
import type { Dashboard as D } from "../lib/types";
import { DASHBOARD_RANGES, isRange } from "../lib/ranges";
import { useApi } from "../lib/useApi";
import { useQuery } from "../lib/useQuery";
import { useTitle } from "../lib/useTitle";
import { ActivityTable } from "./Activities";

export function Dashboard() {
  useTitle("Dashboard");
  const { update, int } = useQuery();
  const days = int("days", 30, isRange(DASHBOARD_RANGES));
  const reviewDays = Math.min(days, 365);
  const { data, state } = useApi<D>(`/api/dashboard?days=${days}`);

  return (
    <>
      <div className="page-head">
        <h1>Dashboard</h1>
        <div className="controls">
          <CopyForClaude path={`/api/claude/overview?days=${reviewDays}`} label={`Review last ${reviewDays} days with Claude`} />
          <RangePicker days={days} ranges={DASHBOARD_RANGES} onChange={(d) => update({ days: d })} />
        </div>
      </div>
      <State {...state} cards={5} />
      {data && (
        <div className="grid-2 fill-last">
          <HealthCard tiles={data.tiles} goals={data.goals} />
          <Card title="Steps">
            <TrendLine rows={data.trend} x="day" height={330} series={[{ name: "Steps", key: "steps", type: "bar" }]} />
          </Card>
          <Card title="Resting HR and HRV">
            <TrendLine
              rows={data.trend}
              x="day"
              yNames={["bpm", "ms"]}
              series={[
                { name: "Resting HR", key: "resting_hr" },
                { name: "HRV", key: "hrv", yAxis: 1 },
              ]}
            />
          </Card>
          <Card title="Sleep">
            <TrendLine
              rows={data.trend}
              x="day"
              yNames={["hours", "score"]}
              series={[
                { name: "Hours", key: "sleep_h", type: "bar" },
                { name: "Score", key: "sleep_score", yAxis: 1 },
              ]}
            />
          </Card>
          <Card title="Stress and Body Battery">
            <TrendLine
              rows={data.trend}
              x="day"
              series={[
                { name: "Stress avg", key: "stress_avg" },
                { name: "Body Battery high", key: "body_battery_high", area: true },
              ]}
            />
          </Card>
        </div>
      )}
      {data && (
        <Card title="Recent activities" actions={<Link to="/activities">All activities</Link>}>
          <State empty={!data.recent.length} />
          {data.recent.length > 0 && <ActivityTable items={data.recent} />}
        </Card>
      )}
    </>
  );
}
