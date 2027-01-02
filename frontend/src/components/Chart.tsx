import ReactECharts from "echarts-for-react/lib/core";
import type { EChartsOption } from "echarts";
import { echarts } from "../lib/echarts";
import { chartColors, useDark } from "../lib/theme";
import { lang, locale, t } from "../lib/i18n";

type Props = {
  option: (c: ReturnType<typeof chartColors>) => EChartsOption;
  height?: number;
  /** What the chart shows, for screen readers. */
  label: string;
  /** ECharts events, for example `{ click: (p) => … }`. */
  onEvents?: Record<string, (params: unknown) => void>;
};

type Axis = { type?: string; axisLabel?: object };

/** Value axes write numbers the way the chosen language does. An axis with its own formatter keeps it. */
function localNumbers<T>(axis: T): T {
  if (Array.isArray(axis)) return axis.map(localNumbers) as T;
  const a = axis as Axis | undefined;
  if (a?.type !== "value") return axis;
  return { ...a, axisLabel: { formatter: (v: number) => v.toLocaleString(locale()), ...a.axisLabel } } as T;
}

/** ECharts wrapper that applies light/dark colours from the system theme. */
export function Chart({ option, height = 260, label, onEvents }: Readonly<Props>) {
  const dark = useDark();
  const c = chartColors(dark);
  const base: EChartsOption = {
    backgroundColor: c.bg,
    color: c.series,
    textStyle: { color: c.text, fontFamily: "inherit" },
    tooltip: { trigger: "axis", confine: true },
    grid: { left: 44, right: 16, top: 28, bottom: 28, containLabel: false },
  };
  const own = option(c);
  const merged: EChartsOption = { ...base, ...own, xAxis: localNumbers(own.xAxis), yAxis: localNumbers(own.yAxis) };
  return (
    <div role="img" aria-label={label}>
      <ReactECharts echarts={echarts} notMerge option={merged} opts={{ locale: lang() === "vi" ? "VI" : "EN" }} style={{ height, width: "100%" }} onEvents={onEvents} />
    </div>
  );
}

/** One-line summary of a series for a chart label, for example "Steps: latest 8,000, lowest 3,000, highest 14,000". */
export function describe(name: string, values: (number | null | undefined)[], format: (v: number) => string = (v) => v.toLocaleString(locale(), { maximumFractionDigits: 1 })): string {
  const v = values.filter((x): x is number => x != null);
  if (!v.length) return t("training.chart.noData", { name });
  const [min, max] = v.reduce(([lo, hi], x) => [Math.min(lo, x), Math.max(hi, x)], [v[0], v[0]]);
  return t("training.chart.summary", { name, latest: format(v[v.length - 1]), min: format(min), max: format(max) });
}

export function axisStyle(c: ReturnType<typeof chartColors>) {
  return {
    axisLine: { lineStyle: { color: c.grid } },
    axisLabel: { color: c.muted },
    splitLine: { lineStyle: { color: c.grid } },
  };
}
