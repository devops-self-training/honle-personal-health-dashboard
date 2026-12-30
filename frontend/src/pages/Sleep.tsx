import { Card, State } from "../components/Card";
import { Chart, axisStyle, describe } from "../components/Chart";
import { AiHealthReview } from "../components/AiHealthReview";
import { Hypnogram } from "../components/Hypnogram";
import { RangePicker } from "../components/RangePicker";
import { TrendLine } from "../components/charts/TrendLine";
import { fmt, isoDaysAgo } from "../lib/format";
import { STAGES, TYPICAL, nightFacts, nightName, stageColor, versusUsual } from "../lib/sleep";
import { chartColors, useDark } from "../lib/theme";
import type { Insight, SleepNight, SleepRow } from "../lib/types";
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

const DAY = /^\d{4}-\d{2}-\d{2}$/;
const minutes = (s: number) => fmt.duration(s);
const pct = (v: number | null) => (v == null ? "–" : `${Math.round(v * 100)}%`);

/** "7h 28m" with the units set small, so the numbers carry the figure. */
function BigDuration({ seconds }: Readonly<{ seconds: number | null }>) {
  if (seconds == null) return <span className="night-figure">–</span>;
  const total = Math.round(seconds / 60);
  const [h, m] = [Math.floor(total / 60), total % 60];
  return (
    <span className="night-figure" aria-label={`${h} hours ${m} minutes`}>
      {h}
      <small>h</small> {String(m).padStart(2, "0")}
      <small>m</small>
    </span>
  );
}

function Fact({ term, value, note }: Readonly<{ term: string; value: string; note?: string | null }>) {
  return (
    <div>
      <dt>{term}</dt>
      <dd>
        {value}
        {note && <span className="fact-note">{note}</span>}
      </dd>
    </div>
  );
}

function NightDetail({ day, onPick }: Readonly<{ day: string; onPick: (day: string | null) => void }>) {
  const { data, state, fresh } = useApi<SleepNight>(`/api/sleep/night/${day}`);
  const c = chartColors(useDark());
  if (!data || !fresh) return <State {...state} cards={2} />;

  const { night, stages, hr, hrv, resting_hr: rhr, usual } = data;
  const f = nightFacts(data);
  const vsUsual = versusUsual(night.duration_s, usual.duration_s, minutes, 10 * 60);
  const asleep = night.duration_s ?? 0;
  const lowest = hr.length ? hr.reduce((a, b) => (b.bpm < a.bpm ? b : a), hr[0]) : null;

  return (
    <>
      <section className="card night" aria-labelledby="night-name">
        <header className="night-head">
          <h2 id="night-name">{nightName(night.day)}</h2>
          <div className="night-nav">
            <button onClick={() => onPick(data.older)} disabled={!data.older} aria-label="Older night">
              ‹
            </button>
            <button onClick={() => onPick(data.newer)} disabled={!data.newer} aria-label="Newer night">
              ›
            </button>
            {data.newer && <button onClick={() => onPick(null)}>Last night</button>}
          </div>
        </header>
        <p className="night-lead">
          <BigDuration seconds={night.duration_s} />
          <span>
            asleep, from {fmt.clock(night.start_local)} to {fmt.clock(night.end_local)}
            {f.inBedS != null && `, ${fmt.duration(f.inBedS)} in bed`}.{vsUsual && ` ${vsUsual[0].toUpperCase()}${vsUsual.slice(1)}.`}
          </span>
        </p>
        <dl className="night-facts">
          <Fact term="Sleep score" value={fmt.int(night.score)} note={usual.score != null ? `usual ${fmt.int(usual.score)}` : null} />
          <Fact term="Efficiency" value={pct(f.efficiency)} note="of time in bed" />
          {f.latencyS != null && <Fact term="Fell asleep in" value={fmt.duration(f.latencyS)} />}
          {f.wakeUps != null && <Fact term="Woke up" value={f.wakeUps === 1 ? "once" : `${f.wakeUps} times`} />}
          {f.longestS != null && <Fact term="Longest unbroken sleep" value={fmt.duration(f.longestS)} />}
          <Fact term="HRV overnight" value={hrv?.last_night_avg != null ? `${fmt.int(hrv.last_night_avg)} ms` : "–"} note={usual.hrv != null ? `usual ${fmt.int(usual.hrv)}` : null} />
          <Fact term="Resting heart rate" value={rhr != null ? `${fmt.int(rhr)} bpm` : "–"} note={usual.resting_hr != null ? `usual ${fmt.int(usual.resting_hr)}` : null} />
          {night.avg_spo2 != null && <Fact term="Blood oxygen" value={`${fmt.int(night.avg_spo2)}%`} />}
          {night.avg_respiration != null && <Fact term="Breathing" value={`${fmt.num(night.avg_respiration)} brpm`} />}
        </dl>
      </section>

      <Card title="Through the night">
        {stages.length ? (
          <Hypnogram stages={stages} />
        ) : (
          <p className="state">No stage timeline for this night. The Garmin Personal API sends only the night's totals. The timeline comes only from nights pushed by a Garmin Health API connection.</p>
        )}
      </Card>

      <div className="grid-2">
        <Card title="Where the night went">
          <ul className="stage-share">
            {STAGES.map(({ key, name, field }) => {
              const seconds = night[field];
              const base = key === "awake" ? f.inBedS : asleep;
              const share = seconds != null && base ? seconds / base : null;
              const usualS = usual[field];
              const usualBase = key === "awake" && usualS != null && usual.duration_s ? usual.duration_s + usualS : usual.duration_s;
              const usualShare = usualS != null && usualBase ? usualS / usualBase : null;
              const t = TYPICAL[key];
              return (
                <li key={key}>
                  <div className="stage-share-head">
                    <span>
                      <i style={{ background: stageColor(c.sleep, key) }} aria-hidden="true" />
                      {name}
                    </span>
                    <span className="num">
                      {fmt.duration(seconds)}, {pct(share)}
                    </span>
                  </div>
                  <div className="stage-bar" aria-hidden="true">
                    <span className="stage-typical" style={{ left: `${t.low * 100}%`, width: `${(t.high - t.low) * 100}%` }} />
                    <span className="stage-fill" style={{ width: `${Math.min(1, share ?? 0) * 100}%`, background: stageColor(c.sleep, key) }} />
                    {usualShare != null && <span className="stage-usual" style={{ left: `${Math.min(1, usualShare) * 100}%` }} />}
                  </div>
                  <p className="muted small">
                    {t.text}
                    {usualShare != null && `. Yours lately: ${pct(usualShare)}`}
                  </p>
                </li>
              );
            })}
          </ul>
          <p className="muted small">
            The shaded band is the usual range for adults; the tick is your average over the {usual.nights} nights before this one.
          </p>
        </Card>

        <Card title="Heart rate">
          {hr.length ? (
            <>
              <Chart
                height={240}
                label={`Average heart rate per hour through the night. ${describe("Heart rate", hr.map((h) => h.bpm))}.`}
                option={(cc) => ({
                  grid: { left: 40, right: 16, top: 16, bottom: 28 },
                  tooltip: { trigger: "axis", valueFormatter: (v: unknown) => `${v} bpm` },
                  xAxis: { type: "time", ...axisStyle(cc), axisLabel: { color: cc.muted, formatter: "{HH}:{mm}" }, splitLine: { show: false } },
                  yAxis: { type: "value", scale: true, ...axisStyle(cc) },
                  series: [
                    {
                      name: "Heart rate",
                      type: "line",
                      smooth: true,
                      showSymbol: false,
                      lineStyle: { width: 2, color: cc.series[1] },
                      itemStyle: { color: cc.series[1] },
                      data: hr.map((h) => [h.hour, h.bpm]),
                      ...(rhr != null && {
                        markLine: { silent: true, symbol: "none", label: { formatter: "Resting", color: cc.muted }, lineStyle: { color: cc.muted, type: "dashed" }, data: [{ yAxis: rhr }] },
                      }),
                    },
                  ],
                })}
              />
              {lowest && (
                <p className="muted small">
                  Lowest hour: {fmt.int(lowest.bpm)} bpm, from {fmt.clock(lowest.hour)}. Hourly averages of all-day heart rate.
                </p>
              )}
            </>
          ) : (
            <p className="state">No heart rate recorded for this night.</p>
          )}
        </Card>
      </div>
    </>
  );
}

export function Sleep() {
  useTitle("Sleep");
  const { params, update, int } = useQuery();
  const days = int("days", 30, isRange());
  const { data, state } = useApi<SleepRow[]>(`/api/sleep?from=${isoDaysAgo(days)}`);
  const insights = useApi<Insight[]>("/api/sleep/insights");
  const asked = params.get("night");
  const night = asked && DAY.test(asked) ? asked : data?.[data.length - 1]?.day ?? null;
  const pick = (day: string | null) => update({ night: day });
  const h = (s: number | null) => (s != null ? +(s / 3600).toFixed(2) : null);
  // Clicking a night in a chart opens it above.
  const onEvents = { click: (p: unknown) => {
    const v = (p as { value?: unknown[] }).value;
    if (Array.isArray(v) && typeof v[0] === "string") {
      pick(v[0]);
      window.scrollTo({ top: 0, behavior: "smooth" });
    }
  } };

  return (
    <>
      <div className="page-head">
        <h1>Sleep</h1>
        <RangePicker days={days} onChange={(d) => update({ days: d })} />
      </div>

      <State {...state} cards={3} empty={data?.length === 0} />
      {night && <NightDetail day={night} onPick={pick} />}

      {data && data.length > 0 && (
        <>
          <h2 className="section-title">The last {days === 3650 ? `${data.length} nights` : `${days} days`}</h2>
          <p className="muted small section-note">Pick a night in a chart to see it above.</p>
          <div className="grid-2">
            <Card title="Sleep stages">
              <Chart
                height={280}
                onEvents={onEvents}
                label={`Hours in each sleep stage per night. ${STAGES.map((s) => describe(s.name, data.map((r) => h(r[s.field])))).join(". ")}.`}
                option={(c) => ({
                  legend: { top: 0, textStyle: { color: c.muted } },
                  grid: { left: 44, right: 16, top: 32, bottom: 28 },
                  xAxis: { type: "time", ...axisStyle(c), splitLine: { show: false } },
                  yAxis: { type: "value", name: "hours", nameTextStyle: { color: c.muted }, ...axisStyle(c) },
                  color: c.sleep,
                  series: STAGES.map((s) => ({
                    name: s.name,
                    type: "bar",
                    stack: "s",
                    barMaxWidth: 18,
                    cursor: "pointer",
                    data: data.map((r) => ({ value: [r.day, h(r[s.field])], itemStyle: r.day === night ? undefined : { opacity: night ? 0.55 : 1 } })),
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
                onEvents={onEvents}
                label={`Bedtime and wake time for ${data.length} nights.`}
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
                      { name: "Bedtime", type: "scatter", symbolSize: 7, cursor: "pointer", data: data.map((r) => [r.day, toH(r.start_local)]) },
                      { name: "Wake", type: "scatter", symbolSize: 7, cursor: "pointer", data: data.map((r) => [r.day, toH(r.end_local)]) },
                    ],
                  };
                }}
              />
            </Card>
            <Card title="Recommendations">
              <State {...insights.state} />
              {insights.data?.length === 0 && <p className="state">Recommendations start after 3 to 5 nights of sleep data.</p>}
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
          </div>
        </>
      )}

      <AiHealthReview days={days} kind="sleep" title="Sleep and recovery review (Workers AI)" />
    </>
  );
}
