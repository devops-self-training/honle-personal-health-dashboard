import { Card, State } from "../components/Card";
import { RangePicker } from "../components/RangePicker";
import { StatTile } from "../components/StatTile";
import { TrendLine } from "../components/charts/TrendLine";
import { fmt, isoDaysAgo } from "../lib/format";
import { isRange } from "../lib/ranges";
import { useApi } from "../lib/useApi";
import { useQuery } from "../lib/useQuery";
import { useTitle } from "../lib/useTitle";

type BodyData = {
  body_comp: { measured_at: string; weight_kg: number | null; bmi: number | null; body_fat_pct: number | null; muscle_mass_kg: number | null }[];
  hrv: { day: string; last_night_avg: number | null; last_night_5min_high: number | null }[];
  metrics: { day: string; vo2max: number | null; fitness_age: number | null }[];
};

function last<T>(rows: T[], key: keyof T) {
  for (let i = rows.length - 1; i >= 0; i--) if (rows[i][key] != null) return rows[i][key] as unknown as number;
  return null;
}

export function Body() {
  useTitle("Body and HRV");
  const { update, int } = useQuery();
  const days = int("days", 365, isRange());
  const { data, state } = useApi<BodyData>(`/api/body?from=${isoDaysAgo(days)}`);
  const empty = data && !data.body_comp.length && !data.hrv.length && !data.metrics.length;
  return (
    <>
      <div className="page-head">
        <h1>Body and HRV</h1>
        <RangePicker days={days} onChange={(d) => update({ days: d })} />
      </div>
      <State {...state} cards={3} empty={!!empty} />
      {data && !empty && (
        <>
          <div className="tiles">
            <StatTile label="Weight" value={last(data.body_comp, "weight_kg") != null ? `${fmt.num(last(data.body_comp, "weight_kg"))} kg` : "–"} />
            <StatTile label="Body fat" value={last(data.body_comp, "body_fat_pct") != null ? `${fmt.num(last(data.body_comp, "body_fat_pct"))}%` : "–"} />
            <StatTile label="HRV (last night)" value={`${fmt.int(last(data.hrv, "last_night_avg"))} ms`} />
            <StatTile label="VO₂ max" value={fmt.num(last(data.metrics, "vo2max"))} />
            <StatTile label="Fitness age" value={fmt.int(last(data.metrics, "fitness_age"))} />
          </div>
          <div className="grid-2">
            {data.hrv.length > 0 && (
              <Card title="HRV">
                <TrendLine
                  rows={data.hrv}
                  x="day"
                  series={[
                    { name: "Nightly avg", key: "last_night_avg" },
                    { name: "5-min high", key: "last_night_5min_high" },
                  ]}
                />
              </Card>
            )}
            {data.body_comp.length > 0 && (
              <Card title="Weight and body fat">
                <TrendLine
                  sparse
                  rows={data.body_comp}
                  x="measured_at"
                  yNames={["kg", "%"]}
                  series={[
                    { name: "Weight", key: "weight_kg" },
                    { name: "Body fat", key: "body_fat_pct", yAxis: 1 },
                  ]}
                />
              </Card>
            )}
            {data.metrics.length > 0 && (
              <Card title="VO₂ max">
                <TrendLine sparse rows={data.metrics} x="day" series={[{ name: "VO₂ max", key: "vo2max" }]} />
              </Card>
            )}
          </div>
        </>
      )}
    </>
  );
}
