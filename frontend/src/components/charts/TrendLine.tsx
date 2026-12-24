import type { EChartsOption } from "echarts";
import { Chart, axisStyle, describe } from "../Chart";

type Series = { name: string; key: string; type?: "line" | "bar"; yAxis?: number; area?: boolean };

const DAY_MS = 86_400_000;

/** Day/value pairs, with an empty point after each run of days so a line breaks where days are missing. */
function dailyPoints<T extends Record<string, unknown>>(rows: T[], x: keyof T, key: string): [string, number | null][] {
  const points: [string, number | null][] = [];
  for (const r of rows) {
    const day = String(r[x]);
    const prev = points[points.length - 1];
    if (prev && Date.parse(day) - Date.parse(prev[0]) > DAY_MS) {
      points.push([new Date(Date.parse(prev[0]) + DAY_MS).toISOString().slice(0, 10), null]);
    }
    points.push([day, (r[key] as number | null | undefined) ?? null]);
  }
  return points;
}

/** Trend over time. Daily series show missing days as gaps; `sparse` series are joined, with a marker on each measurement. */
export function TrendLine<T extends Record<string, unknown>>({
  rows,
  x,
  series,
  height,
  yNames,
  sparse = false,
}: {
  rows: T[];
  x: keyof T;
  series: Series[];
  height?: number;
  yNames?: string[];
  sparse?: boolean;
}) {
  const twoAxes = series.some((s) => s.yAxis === 1);
  return (
    <Chart
      height={height}
      label={`Trend chart. ${series.map((s) => describe(s.name, rows.map((r) => r[s.key] as number | null))).join(". ")}.`}
      option={(c) => ({
        legend: series.length > 1 ? { top: 0, textStyle: { color: c.muted } } : undefined,
        grid: { left: 44, right: twoAxes ? 44 : 16, top: series.length > 1 ? 32 : 16, bottom: 28 },
        xAxis: { type: "time", ...axisStyle(c), splitLine: { show: false } },
        yAxis: (twoAxes ? [0, 1] : [0]).map((i) => ({
          type: "value" as const,
          name: yNames?.[i],
          nameTextStyle: { color: c.muted },
          // Bars must start at zero, or their lengths mislead.
          scale: !series.some((s) => s.type === "bar" && (s.yAxis ?? 0) === i),
          ...axisStyle(c),
          splitLine: { show: i === 0, lineStyle: { color: c.grid } },
        })),
        series: series.map((s) => {
          const data = sparse ? rows.map((r) => [r[x], r[s.key] ?? null]) : dailyPoints(rows, x, s.key);
          // A day with no neighbours has no line to draw, so it needs a marker to be visible.
          const alone = (i: number) => data[i][1] != null && data[i - 1]?.[1] == null && data[i + 1]?.[1] == null;
          const markers = s.type !== "bar" && (sparse || data.some((_, i) => alone(i)));
          return {
            name: s.name,
            type: s.type ?? "line",
            yAxisIndex: s.yAxis ?? 0,
            showSymbol: markers,
            symbolSize: sparse || !markers ? 5 : (_: unknown, p: { dataIndex: number }) => (alone(p.dataIndex) ? 5 : 0),
            connectNulls: sparse,
            areaStyle: s.area ? { opacity: 0.12 } : undefined,
            data,
          };
        }) as EChartsOption["series"],
      })}
    />
  );
}
