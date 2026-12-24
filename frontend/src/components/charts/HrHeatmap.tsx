import { Chart } from "../Chart";

const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const HOURS = Array.from({ length: 24 }, (_, h) => String(h).padStart(2, "0"));

/** cells: [hour, weekday(0=Mon), avg bpm] */
export function HrHeatmap({ cells }: { cells: [number, number, number][] }) {
  const values = cells.map((c) => c[2]);
  return (
    <Chart
      height={300}
      label={`Heatmap of average heart rate by weekday and hour, from ${values.length ? Math.min(...values) : "–"} to ${values.length ? Math.max(...values) : "–"} bpm.`}
      option={(c) => ({
        tooltip: {
          trigger: "item",
          formatter: (p: unknown) => {
            const [h, d, v] = (p as { value: [number, number, number] }).value;
            return `${DAYS[d]} ${HOURS[h]}:00<br/><b>${v}</b> bpm avg`;
          },
        },
        grid: { left: 44, right: 16, top: 8, bottom: 64 },
        xAxis: { type: "category", data: HOURS, axisLabel: { color: c.muted }, axisLine: { lineStyle: { color: c.grid } }, splitArea: { show: false } },
        yAxis: { type: "category", data: DAYS, inverse: true, axisLabel: { color: c.muted }, axisLine: { lineStyle: { color: c.grid } } },
        visualMap: {
          min: values.length ? Math.min(...values) : 40,
          max: values.length ? Math.max(...values) : 120,
          orient: "horizontal",
          left: "center",
          bottom: 0,
          itemHeight: 140,
          text: ["bpm", ""],
          textStyle: { color: c.muted },
          inRange: { color: ["#2b6cb0", "#48bb78", "#ecc94b", "#ed8936", "#e53e3e"] },
        },
        series: [{ type: "heatmap", data: cells, itemStyle: { borderColor: "rgba(0,0,0,0)", borderWidth: 1 } }],
      })}
    />
  );
}
