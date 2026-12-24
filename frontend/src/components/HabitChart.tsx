import type { CSSProperties } from "react";
import { fmt } from "../lib/format";
import type { DayInfo } from "../lib/types";
import { Card } from "./Card";

type Result = "met" | "missed" | "none";
type Goals = { steps_goal: number; sleep_target_h: number; week_intensity_goal_min: number };
type Habit = { name: string; goal: string; color: string; met: (d: DayInfo) => boolean | null };

/** Null means there is no data to judge the day by. */
const atLeast = (value: number | null | undefined, goal: number) => (value == null ? null : value >= goal);

function habits(g: Goals): Habit[] {
  const intensity = g.week_intensity_goal_min / 7;
  return [
    { name: "Steps", goal: `${fmt.int(g.steps_goal)} or more`, color: "var(--ring-steps)", met: (d) => atLeast(d.daily?.steps, g.steps_goal) },
    { name: "Sleep", goal: `${fmt.duration(g.sleep_target_h * 3600)} or more`, color: "var(--ring-time)", met: (d) => atLeast(d.sleep?.duration_s, g.sleep_target_h * 3600) },
    // A day without any data was probably not synced, so it is not counted as a missed workout.
    { name: "Activity", goal: "Any recorded", color: "var(--ring-run)", met: (d) => (d.activities.length ? true : d.daily || d.sleep ? false : null) },
    { name: "Intensity", goal: `${fmt.int(Math.ceil(intensity))} min or more`, color: "var(--ring-intensity)", met: (d) => atLeast(d.daily?.intensity_minutes, intensity) },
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

const TEXT: Record<Result, string> = { met: "goal met", missed: "goal missed", none: "no result" };

/** One row per habit and one square per day of the month, judged against the goals in Settings. */
export function HabitChart({ days, goals, today }: { days: Map<string, DayInfo>; goals: Goals; today: string }) {
  const entries = [...days];
  const columns = { "--days": entries.length } as CSSProperties;
  return (
    <Card title="Habits">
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
          const summary = judged ? `${met} of ${judged} days` : "No data";
          return (
            <div className="habit" key={h.name}>
              <div>
                <strong>{h.name}</strong>
                <div className="muted small">{h.goal}</div>
              </div>
              <div className="habit-days" style={{ ...columns, color: h.color }} role="img" aria-label={`${h.name}, ${h.goal}: ${summary}, best streak ${streak}`}>
                {entries.map(([day], i) => (
                  <i key={day} className={results[i]} title={`${fmt.date(day)}: ${TEXT[results[i]]}`} />
                ))}
              </div>
              <div className="habit-total">
                <strong>{summary}</strong>
                <div className="muted small">Best streak {streak}</div>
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
        <span><i className="met" /> Met</span>
        <span><i className="missed" /> Missed</span>
        <span><i className="none" /> No result</span>
      </p>
    </Card>
  );
}
