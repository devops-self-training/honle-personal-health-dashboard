import type { CSSProperties } from "react";
import { fmt } from "../lib/format";
import { t, type MessageKey } from "../lib/i18n";
import type { DayInfo } from "../lib/types";
import { Card } from "./Card";

type Result = "met" | "missed" | "none";
type Goals = { steps_goal: number; sleep_target_h: number; week_intensity_goal_min: number };
type Habit = { name: string; goal: string; color: string; met: (d: DayInfo) => boolean | null };

/** Null means there is no data to judge the day by. */
const atLeast = (value: number | null | undefined, goal: number) => (value == null ? null : value >= goal);

/** A day without any data was probably not synced, so it is not counted as a missed workout. */
function anyActivity(d: DayInfo): boolean | null {
  if (d.activities.length) return true;
  return d.daily || d.sleep ? false : null;
}

function habits(g: Goals): Habit[] {
  const intensity = g.week_intensity_goal_min / 7;
  return [
    { name: t("dashboard.metric.steps"), goal: t("dashboard.habit.orMore", { value: fmt.int(g.steps_goal) }), color: "var(--ring-steps)", met: (d) => atLeast(d.daily?.steps, g.steps_goal) },
    { name: t("dashboard.metric.sleep"), goal: t("dashboard.habit.orMore", { value: fmt.duration(g.sleep_target_h * 3600) }), color: "var(--ring-time)", met: (d) => atLeast(d.sleep?.duration_s, g.sleep_target_h * 3600) },
    { name: t("dashboard.metric.activity"), goal: t("dashboard.habit.anyRecorded"), color: "var(--ring-run)", met: anyActivity },
    { name: t("dashboard.metric.intensity"), goal: t("dashboard.habit.minOrMore", { value: fmt.int(Math.ceil(intensity)) }), color: "var(--ring-intensity)", met: (d) => atLeast(d.daily?.intensity_minutes, intensity) },
  ];
}

function bestStreak(results: Result[]): number {
  let best = 0;
  let run = 0;
  for (const r of results) {
    run = r === "met" ? run + 1 : 0;
    best = Math.max(best, run);
  }
  return best;
}

const TEXT: Record<Result, MessageKey> = { met: "dashboard.habit.goalMet", missed: "dashboard.habit.goalMissed", none: "dashboard.habit.noResult" };

/** One row per habit and one square per day of the month, judged against the goals in Settings. */
export function HabitChart({ days, goals, today }: { days: Map<string, DayInfo>; goals: Goals; today: string }) {
  const entries = [...days];
  const columns = { "--days": entries.length } as CSSProperties;
  return (
    <Card title={t("dashboard.habit.title")}>
      <div className="habits">
        {habits(goals).map((h) => {
          const results = entries.map(([day, info]): Result => {
            const met = h.met(info);
            // Today is not over, so it can be met but not missed yet.
            if (met === null || day > today || (day === today && !met)) return "none";
            return met ? "met" : "missed";
          });
          const met = results.filter((r) => r === "met").length;
          const judged = results.filter((r) => r !== "none").length;
          const streak = bestStreak(results);
          let summary = t("dashboard.habit.noData");
          if (judged) summary = t(judged === 1 ? "dashboard.habit.summary.one" : "dashboard.habit.summary.other", { met, judged });
          return (
            <div className="habit" key={h.name}>
              <div>
                <strong>{h.name}</strong>
                <div className="muted small">{h.goal}</div>
              </div>
              <div className="habit-days" style={{ ...columns, color: h.color }} role="img" aria-label={t("dashboard.habit.aria", { name: h.name, goal: h.goal, summary, streak })}>
                {entries.map(([day], i) => (
                  <i key={day} className={results[i]} title={t("dashboard.habit.dayTitle", { date: fmt.date(day), result: t(TEXT[results[i]]) })} />
                ))}
              </div>
              <div className="habit-total">
                <strong>{summary}</strong>
                <div className="muted small">{t("dashboard.habit.bestStreak", { streak })}</div>
              </div>
            </div>
          );
        })}
        <div className="habit habit-axis" aria-hidden="true">
          <div className="habit-days" style={columns}>
            {entries.map(([day], i) => (
              <span key={day}>{i % 7 === 0 ? i + 1 : ""}</span>
            ))}
          </div>
        </div>
      </div>
      <p className="habit-key muted small">
        <span><i className="met" /> {t("dashboard.habit.met")}</span>
        <span><i className="missed" /> {t("dashboard.habit.missed")}</span>
        <span><i className="none" /> {t("dashboard.habit.none")}</span>
      </p>
    </Card>
  );
}
