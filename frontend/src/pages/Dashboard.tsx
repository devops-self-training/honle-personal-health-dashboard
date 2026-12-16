import { useState } from "react";
import { Link } from "react-router-dom";
import { Card, State } from "../components/Card";
import { RangePicker } from "../components/RangePicker";
import { CopyForClaude } from "../components/CopyForClaude";
import { StatTile } from "../components/StatTile";
import { TrendLine } from "../components/charts/TrendLine";
import { fmt } from "../lib/format";
import type { Dashboard as D } from "../lib/types";
import { useApi } from "../lib/useApi";
import { ActivityTable } from "./Activities";

export function Dashboard() {
  const [days, setDays] = useState(30);
  const { data, error, loading } = useApi<D>(`/api/dashboard?days=${Math.min(days, 730)}`);
  const t = data?.tiles;
  const since = (d?: string | null) => (d ? fmt.date(d) : undefined);

  return (
    <>
      <div className="page-head">
        <h1>Dashboard</h1>
        <div className="controls">
          <CopyForClaude path={`/api/claude/overview?days=${Math.min(Math.max(days, 7), 365)}`} label="Review period with Claude" />
          <RangePicker days={days} onChange={setDays} />
        </div>
      </div>
      <State loading={loading && !data} error={error} />
      {t && (
        <div className="tiles">
          <StatTile label="Steps" value={fmt.int(t.steps.value)} sub={since(t.steps.date)} />
          <StatTile label="Resting HR" value={`${fmt.int(t.resting_hr.value)} bpm`} sub={since(t.resting_hr.date)} />
          <StatTile label="Body Battery" value={fmt.int(t.body_battery.value)} sub={since(t.body_battery.date)} />
          <StatTile label="Stress" value={fmt.int(t.stress.value)} sub={since(t.stress.date)} />
          <StatTile label="Sleep" value={fmt.duration(t.sleep_s.value)} sub={`Score ${fmt.int(t.sleep_score.value)}`} />
          <StatTile label="HRV" value={`${fmt.int(t.hrv.value)} ms`} sub={since(t.hrv.date)} />
          <StatTile label="VO₂ max" value={fmt.num(t.vo2max.value)} sub={since(t.vo2max.date)} />
          <StatTile label="Last 7 days" value={fmt.km(t.week_distance_m.value)} sub={`${t.week_distance_m.count ?? 0} activities`} />
        </div>
      )}
      {data && (
        <div className="grid-2">
          <Card title="Steps">
            <TrendLine rows={data.trend} x="day" series={[{ name: "Steps", key: "steps", type: "bar" }]} />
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
