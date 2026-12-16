import type { EChartsOption } from "echarts";
import { Chart, axisStyle } from "../Chart";

type Series = { name: string; key: string; type?: "line" | "bar"; yAxis?: number; area?: boolean };

export function TrendLine<T extends Record<string, unknown>>({
  rows,
  x,
  series,
  height,
  yNames,
}: {
  rows: T[];
  x: keyof T;
  series: Series[];
  height?: number;
  yNames?: string[];
}) {
  const twoAxes = series.some((s) => s.yAxis === 1);
  return (
    <Chart
      height={height}
      option={(c) => ({
        legend: series.length > 1 ? { top: 0, textStyle: { color: c.muted } } : undefined,
        grid: { left: 44, right: twoAxes ? 44 : 16, top: series.length > 1 ? 32 : 16, bottom: 28 },
        xAxis: { type: "time", ...axisStyle(c), splitLine: { show: false } },
        yAxis: (twoAxes ? [0, 1] : [0]).map((i) => ({
          type: "value" as const,
          name: yNames?.[i],
          nameTextStyle: { color: c.muted },
          scale: true,
          ...axisStyle(c),
          splitLine: { show: i === 0, lineStyle: { color: c.grid } },
        })),
        series: series.map((s) => ({
          name: s.name,
          type: s.type ?? "line",
          yAxisIndex: s.yAxis ?? 0,
          showSymbol: false,
          smooth: s.type !== "bar",
          connectNulls: true,
          areaStyle: s.area ? { opacity: 0.12 } : undefined,
          data: rows.map((r) => [r[x], r[s.key] ?? null]),
        })) as EChartsOption["series"],
      })}
    />
  );
}
