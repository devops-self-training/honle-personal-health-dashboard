import { Card, State } from "../components/Card";
import { AiHealthReview } from "../components/AiHealthReview";
import { RangePicker } from "../components/RangePicker";
import { TrendLine } from "../components/charts/TrendLine";
import { isoDaysAgo } from "../lib/format";
import type { Daily } from "../lib/types";
import { isRange } from "../lib/ranges";
import { useApi } from "../lib/useApi";
import { useQuery } from "../lib/useQuery";
import { useTitle } from "../lib/useTitle";

export function Health() {
  useTitle("Daily health");
  const { update, int } = useQuery();
  const days = int("days", 90, isRange());
  const { data, state } = useApi<Daily[]>(`/api/health/daily?from=${isoDaysAgo(days)}`);
  return (
    <>
      <div className="page-head">
        <h1>Daily health</h1>
        <RangePicker days={days} onChange={(d) => update({ days: d })} />
      </div>
      <AiHealthReview days={days} />
      <State {...state} cards={6} empty={data?.length === 0} />
      {data && data.length > 0 && (
        <div className="grid-2">
          <Card title="Steps">
            <TrendLine rows={data} x="day" series={[{ name: "Steps", key: "steps", type: "bar" }]} />
          </Card>
          <Card title="Resting heart rate">
            <TrendLine rows={data} x="day" series={[{ name: "bpm", key: "resting_hr" }]} />
          </Card>
          <Card title="Calories">
            <TrendLine
              rows={data}
              x="day"
              series={[
                { name: "Total", key: "calories" },
                { name: "Active", key: "active_calories", area: true },
              ]}
            />
          </Card>
          <Card title="Stress">
            <TrendLine rows={data} x="day" series={[{ name: "Average stress", key: "stress_avg", area: true }]} />
          </Card>
          <Card title="Body Battery">
            <TrendLine
              rows={data}
              x="day"
              series={[
                { name: "High", key: "body_battery_high" },
                { name: "Low", key: "body_battery_low" },
              ]}
            />
          </Card>
          <Card title="Intensity minutes">
            <TrendLine rows={data} x="day" series={[{ name: "Minutes", key: "intensity_minutes", type: "bar" }]} />
          </Card>
        </div>
      )}
    </>
  );
}
