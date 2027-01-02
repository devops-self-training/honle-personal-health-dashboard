import { locale, t } from "./i18n";
import type { SleepNight, SleepStage, StageSpan } from "./types";

/** Stage names are getters, so they are looked up in the current language each time they are read. */
const stage = (key: SleepStage, field: "deep_s" | "light_s" | "rem_s" | "awake_s") => ({
  key,
  field,
  get name() {
    return t(`health.stage.${key}`);
  },
});

export const STAGES: { key: SleepStage; readonly name: string; field: "deep_s" | "light_s" | "rem_s" | "awake_s" }[] = [
  stage("deep", "deep_s"),
  stage("light", "light_s"),
  stage("rem", "rem_s"),
  stage("awake", "awake_s"),
];

/** The colour of a stage, from `chartColors().sleep`, which lists deep, light, REM, awake. */
export function stageColor(sleep: string[], stage: SleepStage): string {
  return sleep[STAGES.findIndex((s) => s.key === stage)];
}

/**
 * Usual shares for healthy adults, as broad guides. Deep, light and REM are shares of the time asleep;
 * awake is a share of the time in bed.
 */
const typical = (key: SleepStage, low: number, high: number) => ({
  low,
  high,
  get text() {
    return t(`health.typical.${key}`);
  },
});

export const TYPICAL: Record<SleepStage, { low: number; high: number; readonly text: string }> = {
  deep: typical("deep", 0.13, 0.23),
  light: typical("light", 0.45, 0.6),
  rem: typical("rem", 0.2, 0.25),
  awake: typical("awake", 0, 0.07),
};

const ms = (iso: string) => new Date(iso).getTime();

/** Spans of sleep with no waking between them, for the longest stretch. Gaps of up to a minute do not break one. */
function sleepRuns(stages: StageSpan[]): number[] {
  const runs: number[] = [];
  let start: number | null = null;
  let end = 0;
  for (const s of stages) {
    if (s.stage === "awake") {
      if (start !== null) runs.push(end - start);
      start = null;
      continue;
    }
    if (start === null || ms(s.start) - end > 60_000) {
      if (start !== null) runs.push(end - start);
      start = ms(s.start);
    }
    end = ms(s.end);
  }
  if (start !== null) runs.push(end - start);
  return runs;
}

export type NightFacts = {
  inBedS: number | null;
  efficiency: number | null;
  /** Seconds from going to bed to the first sleep. */
  latencyS: number | null;
  wakeUps: number | null;
  longestS: number | null;
};

export function nightFacts({ night, stages }: SleepNight): NightFacts {
  const inBedS = night.start_local && night.end_local ? (ms(night.end_local) - ms(night.start_local)) / 1000 : null;
  const efficiency = inBedS && night.duration_s ? Math.min(1, night.duration_s / inBedS) : null;
  if (!stages.length) return { inBedS, efficiency, latencyS: null, wakeUps: null, longestS: null };

  const asleep = stages.filter((s) => s.stage !== "awake");
  const first = asleep[0];
  const last = asleep[asleep.length - 1];
  const latencyS = first && night.start_local ? Math.max(0, (ms(first.start) - ms(night.start_local)) / 1000) : null;
  // Waking between the first and the last sleep. Lying awake before sleep or after the last one is not a wake-up.
  const wakeUps = first ? stages.filter((s) => s.stage === "awake" && ms(s.start) >= ms(first.end) && ms(s.end) <= ms(last.start)).length : null;
  const runs = sleepRuns(stages);
  return { inBedS, efficiency, latencyS, wakeUps, longestS: runs.length ? Math.max(...runs) / 1000 : null };
}

/** "35 min more than usual", "about as usual", or null without a usual value. */
export function versusUsual(value: number | null | undefined, usual: number | null | undefined, unit: (v: number) => string, near: number): string | null {
  if (value == null || usual == null) return null;
  const diff = value - usual;
  if (Math.abs(diff) < near) return t("health.usual.about");
  return t(diff > 0 ? "health.usual.more" : "health.usual.less", { amount: unit(Math.abs(diff)) });
}

/** Long date for the night's wake-up day, for example "Tuesday 29 December". */
export function nightName(day: string): string {
  return new Date(day + "T00:00:00").toLocaleDateString(locale(), { weekday: "long", day: "numeric", month: "long" });
}
