import ReactECharts from "echarts-for-react/lib/core";
import type { EChartsOption } from "echarts";
import { echarts } from "../lib/echarts";
import { chartColors, useDark } from "../lib/theme";

type Props = { option: (c: ReturnType<typeof chartColors>) => EChartsOption; height?: number };

/** ECharts wrapper that applies light/dark colours from the system theme. */
export function Chart({ option, height = 260 }: Props) {
  const dark = useDark();
  const c = chartColors(dark);
  const base: EChartsOption = {
    backgroundColor: c.bg,
    color: c.series,
    textStyle: { color: c.text, fontFamily: "inherit" },
    tooltip: { trigger: "axis", confine: true },
    grid: { left: 44, right: 16, top: 28, bottom: 28, containLabel: false },
  };
  return <ReactECharts echarts={echarts} notMerge option={{ ...base, ...option(c) }} style={{ height, width: "100%" }} />;
}

export function axisStyle(c: ReturnType<typeof chartColors>) {
  return {
    axisLine: { lineStyle: { color: c.grid } },
    axisLabel: { color: c.muted },
    splitLine: { lineStyle: { color: c.grid } },
  };
}
