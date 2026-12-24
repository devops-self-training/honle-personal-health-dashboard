export type Range = { label: string; name: string; days: number };

const WEEK: Range = { label: "7d", name: "7 days", days: 7 };
const MONTH: Range = { label: "30d", name: "30 days", days: 30 };
const QUARTER: Range = { label: "90d", name: "90 days", days: 90 };
const YEAR: Range = { label: "1y", name: "1 year", days: 365 };

export const RANGES: Range[] = [WEEK, MONTH, QUARTER, YEAR, { label: "All", name: "All data", days: 3650 }];

/** The dashboard API returns at most two years. */
export const DASHBOARD_RANGES: Range[] = [WEEK, MONTH, QUARTER, YEAR, { label: "2y", name: "2 years", days: 730 }];

export const isRange =
  (ranges: Range[] = RANGES) =>
  (days: number) =>
    ranges.some((r) => r.days === days);
