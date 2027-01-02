import { Card, State } from "../components/Card";
import { AiHealthReview } from "../components/AiHealthReview";
import { RangePicker } from "../components/RangePicker";
import { TrendLine } from "../components/charts/TrendLine";
import { isoDaysAgo } from "../lib/format";
import { t } from "../lib/i18n";
import type { Daily } from "../lib/types";
import { isRange } from "../lib/ranges";
import { useApi } from "../lib/useApi";
import { useQuery } from "../lib/useQuery";
import { useTitle } from "../lib/useTitle";

export function Health() {
  useTitle(t("health.daily.title"));
  const { update, int } = useQuery();
  const days = int("days", 90, isRange());
  const { data, state } = useApi<Daily[]>(`/api/health/daily?from=${isoDaysAgo(days)}`);
  return (
    <>
      <div className="page-head">
        <h1>{t("health.daily.title")}</h1>
        <RangePicker days={days} onChange={(d) => update({ days: d })} />
      </div>
      <AiHealthReview days={days} />
      <State {...state} cards={6} empty={data?.length === 0} />
      {data && data.length > 0 && (
        <div className="grid-2">
          <Card title={t("health.daily.steps")}>
            <TrendLine rows={data} x="day" series={[{ name: t("health.daily.steps"), key: "steps", type: "bar" }]} />
          </Card>
          <Card title={t("health.daily.restingHr")}>
            <TrendLine rows={data} x="day" series={[{ name: "bpm", key: "resting_hr" }]} />
          </Card>
          <Card title={t("health.daily.calories")}>
            <TrendLine
              rows={data}
              x="day"
              series={[
                { name: t("health.daily.total"), key: "calories" },
                { name: t("health.daily.active"), key: "active_calories", area: true },
              ]}
            />
          </Card>
          <Card title={t("health.daily.stress")}>
            <TrendLine rows={data} x="day" series={[{ name: t("health.daily.avgStress"), key: "stress_avg", area: true }]} />
          </Card>
          <Card title={t("health.daily.bodyBattery")}>
            <TrendLine
              rows={data}
              x="day"
              series={[
                { name: t("health.daily.high"), key: "body_battery_high" },
                { name: t("health.daily.low"), key: "body_battery_low" },
              ]}
            />
          </Card>
          <Card title={t("health.daily.intensity")}>
            <TrendLine rows={data} x="day" series={[{ name: t("health.daily.minutes"), key: "intensity_minutes", type: "bar" }]} />
          </Card>
        </div>
      )}
    </>
  );
}
