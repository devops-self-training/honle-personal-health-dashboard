import { Chart, describe } from "../Chart";

export function CalendarHeatmap({ year, data, unit }: { year: number; data: [string, number][]; unit: string }) {
  const values = data.map((d) => d[1]);
  const max = values.length ? Math.max(...values) : 1;
  const min = values.length ? Math.min(...values) : 0;
  return (
    <div className="scroll-x">
      <div style={{ minWidth: 760 }}>
        <Chart
          height={200}
          label={`Calendar heatmap for ${year}, ${data.length} days with data. ${describe(unit, values)}.`}
          option={(c) => ({
            tooltip: {
              trigger: "item",
              formatter: (p: unknown) => {
                const v = (p as { value: [string, number] }).value;
                return `${v[0]}<br/><b>${v[1]}</b> ${unit}`;
              },
            },
            visualMap: {
              min: min === max ? 0 : min,
              max,
              calculable: false,
              orient: "horizontal",
              left: "center",
              bottom: 0,
              itemHeight: 120,
              textStyle: { color: c.muted },
              inRange: { color: c.heat.slice(1) },
            },
            calendar: {
              range: String(year),
              top: 24,
              left: 36,
              right: 12,
              cellSize: ["auto", 14],
              itemStyle: { color: c.heat[0], borderColor: c.bg === "transparent" ? c.grid : c.bg, borderWidth: 2 },
              splitLine: { show: false },
              dayLabel: { color: c.muted, firstDay: 1, nameMap: ["S", "M", "T", "W", "T", "F", "S"] },
              monthLabel: { color: c.muted },
              yearLabel: { show: false },
            },
            series: [{ type: "heatmap", coordinateSystem: "calendar", data }],
          })}
        />
      </div>
    </div>
  );
}
