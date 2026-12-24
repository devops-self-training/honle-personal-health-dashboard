import { Card, State } from "../components/Card";
import { Chart, axisStyle, describe } from "../components/Chart";
import { AiHealthReview } from "../components/AiHealthReview";
import { RangePicker } from "../components/RangePicker";
import { StatTile } from "../components/StatTile";
import { TrendLine } from "../components/charts/TrendLine";
import { fmt, isoDaysAgo } from "../lib/format";
import type { Insight, SleepRow } from "../lib/types";
import { isRange } from "../lib/ranges";
import { useApi } from "../lib/useApi";
import { useQuery } from "../lib/useQuery";
import { useTitle } from "../lib/useTitle";

const LABELS: Record<string, string> = {
  nights: "Nights",
  avg_hours: "Average hours",
  target_hours: "Target hours",
  debt_hours: "Debt (h)",
  bedtime_sd_min: "Bedtime spread (min)",
  median_bedtime: "Median bedtime",
  median_wake: "Median wake",
  suggested_bedtime: "Suggested bedtime",
  deep_share: "Deep share",
  rem_share: "REM share",
  hrv_recent: "HRV 3-night (ms)",
  hrv_baseline: "HRV baseline (ms)",
  rhr_recent: "RHR 3-day (bpm)",
  rhr_baseline: "RHR baseline (bpm)",
  late_nights: "Nights after late hard workout",
  late_avg_score: "Their avg score",
  other_avg_score: "Other nights avg score",
};

function value(key: string, v: number | string) {
  if (typeof v === "number" && key.endsWith("_share")) return `${Math.round(v * 100)}%`;
  return String(v);
}

export function Sleep() {
  useTitle("Sleep");
  const { update, int } = useQuery();
  const days = int("days", 30, isRange());
  const { data, state } = useApi<SleepRow[]>(`/api/sleep?from=${isoDaysAgo(days)}`);
  const insights = useApi<Insight[]>("/api/sleep/insights");
  const last = data?.[data.length - 1];
  const avg = (k: keyof SleepRow) => {
    const v = (data ?? []).map((r) => r[k] as number | null).filter((x): x is number => x != null);
    return v.length ? v.reduce((a, b) => a + b, 0) / v.length : null;
  };
  const h = (s: number | null) => (s != null ? +(s / 3600).toFixed(2) : null);

  return (
    <>
      <div className="page-head">
        <h1>Sleep</h1>
        <RangePicker days={days} onChange={(d) => update({ days: d })} />
      </div>
      <AiHealthReview days={days} kind="sleep" title="Sleep and recovery review (Workers AI)" />

      <Card title="Recommendations">
        <State {...insights.state} />
        {insights.data?.length === 0 && <p className="state">Need at least 3–5 nights of sleep data for recommendations.</p>}
        <div className="insights">
          {insights.data?.map((i) => (
            <article key={i.id} className={`insight ${i.level}`}>
              <h3>{i.title}</h3>
              <p>{i.detail}</p>
              <dl>
                {Object.entries(i.numbers).map(([k, v]) => (
                  <div key={k}>
                    <dt>{LABELS[k] ?? k}</dt>
                    <dd>{value(k, v)}</dd>
                  </div>
                ))}
              </dl>
            </article>
          ))}
        </div>
        <p className="muted small">Based on general sleep-hygiene guidance. Not medical advice.</p>
      </Card>

      <State {...state} cards={3} empty={data?.length === 0} />
      {data && data.length > 0 && (
        <>
          <div className="tiles">
            <StatTile label="Last night" value={fmt.duration(last?.duration_s)} sub={`Score ${fmt.int(last?.score)}`} />
            <StatTile label="Bed / wake" value={`${fmt.clock(last?.start_local)} – ${fmt.clock(last?.end_local)}`} sub={fmt.date(last?.day)} />
            <StatTile label={`Average (${days === 3650 ? "all" : days + "d"})`} value={fmt.duration(avg("duration_s"))} sub={`Score ${fmt.int(avg("score"))}`} />
            <StatTile label="Avg SpO₂" value={avg("avg_spo2") != null ? `${fmt.int(avg("avg_spo2"))}%` : "–"} />
            <StatTile label="Avg respiration" value={avg("avg_respiration") != null ? `${fmt.num(avg("avg_respiration"))} brpm` : "–"} />
          </div>
          <div className="grid-2">
            <Card title="Sleep stages">
              <Chart
                height={280}
                label={`Hours in each sleep stage per night. ${(["deep_s", "light_s", "rem_s", "awake_s"] as const).map((k, i) => describe(["Deep", "Light", "REM", "Awake"][i], data.map((r) => h(r[k])))).join(". ")}.`}
                option={(c) => ({
                  legend: { top: 0, textStyle: { color: c.muted } },
                  grid: { left: 44, right: 16, top: 32, bottom: 28 },
                  xAxis: { type: "time", ...axisStyle(c), splitLine: { show: false } },
                  yAxis: { type: "value", name: "hours", nameTextStyle: { color: c.muted }, ...axisStyle(c) },
                  color: c.sleep,
                  series: (["deep_s", "light_s", "rem_s", "awake_s"] as const).map((k, i) => ({
                    name: ["Deep", "Light", "REM", "Awake"][i],
                    type: "bar",
                    stack: "s",
                    barMaxWidth: 18,
                    data: data.map((r) => [r.day, h(r[k])]),
                  })),
                })}
              />
            </Card>
            <Card title="Sleep score">
              <TrendLine rows={data} x="day" height={280} series={[{ name: "Score", key: "score", area: true }]} />
            </Card>
            <Card title="Bedtime and wake time">
              <Chart
                height={280}
                label={`Bedtime and wake time for ${data.length} nights. Last night: ${fmt.clock(last?.start_local)} to ${fmt.clock(last?.end_local)}.`}
                option={(c) => {
                  // Hours after 18:00 the previous evening, so midnight crossings plot continuously.
                  const toH = (iso: string | null) => {
                    if (!iso) return null;
                    const d = new Date(iso);
                    const v = d.getHours() + d.getMinutes() / 60;
                    return +(v < 18 ? v + 6 : v - 18).toFixed(2);
                  };
                  const label = (v: number) => `${String(Math.floor((v + 18) % 24)).padStart(2, "0")}:00`;
                  return {
                    legend: { top: 0, textStyle: { color: c.muted } },
                    grid: { left: 52, right: 16, top: 32, bottom: 28 },
                    tooltip: { trigger: "axis", valueFormatter: (v: unknown) => (typeof v === "number" ? label(v).slice(0, 2) + ":" + String(Math.round((v % 1) * 60)).padStart(2, "0") : "–") },
                    xAxis: { type: "time", ...axisStyle(c), splitLine: { show: false } },
                    yAxis: { type: "value", inverse: true, min: 2, max: 18, interval: 2, axisLabel: { color: c.muted, formatter: label }, splitLine: { lineStyle: { color: c.grid } } },
                    series: [
                      { name: "Bedtime", type: "scatter", symbolSize: 7, data: data.map((r) => [r.day, toH(r.start_local)]) },
                      { name: "Wake", type: "scatter", symbolSize: 7, data: data.map((r) => [r.day, toH(r.end_local)]) },
                    ],
                  };
                }}
              />
            </Card>
          </div>
        </>
      )}
    </>
  );
}
