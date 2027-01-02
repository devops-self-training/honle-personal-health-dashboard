import { BarChart, LineChart, ScatterChart } from "echarts/charts";
import { GridComponent, LegendComponent, MarkLineComponent, TooltipComponent } from "echarts/components";
import * as echarts from "echarts/core";
import { CanvasRenderer } from "echarts/renderers";

// Only the parts this app uses. A new chart type or component must be added here, or ECharts will not draw it.
echarts.use([
  BarChart,
  LineChart,
  ScatterChart,
  GridComponent,
  LegendComponent,
  MarkLineComponent,
  TooltipComponent,
  CanvasRenderer,
]);

// English is built in, and ECharts takes what is missing here from it. Chart axes use these names.
const months = Array.from({ length: 12 }, (_, i) => i + 1);
echarts.registerLocale("VI", {
  time: {
    month: months.map((m) => `Tháng ${m}`),
    monthAbbr: months.map((m) => `Thg ${m}`),
    dayOfWeek: ["Chủ Nhật", "Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy"],
    dayOfWeekAbbr: ["CN", "T2", "T3", "T4", "T5", "T6", "T7"],
  },
} as Parameters<typeof echarts.registerLocale>[1]);

export { echarts };
