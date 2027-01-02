import { locale, t } from "../../lib/i18n";

/** An illustrative day for the landing page, not anyone's real data. Hours run from 0 to 24. */

export type Stage = "awake" | "rem" | "light" | "deep";

/** Sleep spans: [stage, from hour, to hour]. */
export const SLEEP: [Stage, number, number][] = [
  ["light", 0, 0.4], ["deep", 0.4, 1.3], ["light", 1.3, 1.7], ["rem", 1.7, 2], ["light", 2, 2.5], ["deep", 2.5, 3.1],
  ["light", 3.1, 3.6], ["rem", 3.6, 4.1], ["awake", 4.1, 4.2], ["light", 4.2, 5], ["deep", 5, 5.3], ["light", 5.3, 5.9],
  ["rem", 5.9, 6.6], ["light", 6.6, 6.9], ["awake", 6.9, 7], ["awake", 23.2, 23.4], ["light", 23.4, 23.8], ["deep", 23.8, 24],
];

/** Steps per hour, 0 to 23. The run is at 18:00. */
export const STEPS = [0, 0, 0, 0, 0, 0, 0, 900, 1400, 400, 300, 600, 1300, 500, 300, 400, 700, 1100, 6200, 900, 500, 300, 100, 0];

const RUN: [number, number] = [18, 18.9];
const asleep = (h: number) => h < 7 || h >= 23.2;
const running = (h: number) => h >= RUN[0] && h < RUN[1];

export function heart(h: number): number {
  if (asleep(h)) return 50 + 4 * Math.sin(h * 2.1);
  if (running(h)) return 148 + 6 * Math.sin(h * 9);
  return 66 + 10 * Math.sin(h * 1.7) + 6 * Math.sin(h * 4.3);
}

/** Body Battery: charges overnight, drains through the day, faster on the run. */
export function battery(h: number): number {
  if (h < 7) return 34 + (h / 7) * 52;
  if (h >= 23.2) return 22 + (h - 23.2) * 6;
  const drain = Math.min(h, 18) - 7 + (h > 18 ? Math.min(h - 18, 0.9) * 18 + Math.max(0, h - 18.9) : 0);
  return Math.max(18, 86 - drain * 3.2);
}

/** What the readout shows for one moment of the day. */
export function moment(h: number) {
  const span = SLEEP.find(([, a, b]) => a <= h && h < b);
  const steps = STEPS[Math.min(23, Math.floor(h))];
  const count = steps.toLocaleString(locale());
  let activity = t("landing.day.still");
  if (steps) activity = t(steps === 1 ? "landing.day.stepsOne" : "landing.day.steps", { count });
  if (running(h)) activity = t(steps === 1 ? "landing.day.runningOne" : "landing.day.running", { count });
  const hh = Math.floor(h) % 24;
  const mm = Math.floor((h % 1) * 60);
  return {
    time: `${String(hh).padStart(2, "0")}:${String(mm).padStart(2, "0")}`,
    sleep: span ? t(`landing.day.stage.${span[0]}`) : t("landing.day.up"),
    activity,
    heart: Math.round(heart(h)),
    battery: Math.round(battery(h)),
  };
}
