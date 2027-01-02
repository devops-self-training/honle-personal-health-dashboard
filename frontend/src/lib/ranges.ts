import { t, type MessageKey } from "./i18n";

export type Range = { label: string; name: string; days: number };

/** Label and name are getters, so they are read in the current language each time they render. */
const range = (key: "7d" | "30d" | "90d" | "1y" | "2y" | "all", days: number): Range => ({
  get label() {
    return t(`training.range.${key}` as MessageKey);
  },
  get name() {
    return t(`training.range.${key}Name` as MessageKey);
  },
  days,
});

const WEEK = range("7d", 7);
const MONTH = range("30d", 30);
const QUARTER = range("90d", 90);
const YEAR = range("1y", 365);

export const RANGES: Range[] = [WEEK, MONTH, QUARTER, YEAR, range("all", 3650)];

/** The dashboard API returns at most two years. */
export const DASHBOARD_RANGES: Range[] = [WEEK, MONTH, QUARTER, YEAR, range("2y", 730)];

export const isRange =
  (ranges: Range[] = RANGES) =>
  (days: number) =>
    ranges.some((r) => r.days === days);
