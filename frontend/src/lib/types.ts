export type Activity = {
  id: number;
  name: string | null;
  activity_type: string;
  start_time: string;
  start_local: string;
  duration_s: number | null;
  distance_m: number | null;
  elevation_gain_m: number | null;
  avg_hr: number | null;
  max_hr: number | null;
  avg_speed_mps: number | null;
  pace_min_per_km: number | null;
  calories: number | null;
  training_effect: number | null;
  source: string;
};

export type Tile = { value: number | null; date?: string | null; count?: number };

export type Dashboard = {
  tiles: Record<string, Tile>;
  goals: { steps: number; week_intensity_min: number; run_km: number; week_km: number; sleep_h: number };
  trend: { day: string; steps?: number; resting_hr?: number; stress_avg?: number; body_battery_high?: number; sleep_h?: number; sleep_score?: number; hrv?: number }[];
  recent: Activity[];
};

export type Daily = {
  day: string;
  steps: number | null;
  resting_hr: number | null;
  calories: number | null;
  active_calories: number | null;
  stress_avg: number | null;
  body_battery_high: number | null;
  body_battery_low: number | null;
  intensity_minutes: number | null;
};

export type SleepRow = {
  day: string;
  start_local: string | null;
  end_local: string | null;
  duration_s: number | null;
  deep_s: number | null;
  light_s: number | null;
  rem_s: number | null;
  awake_s: number | null;
  score: number | null;
  avg_spo2: number | null;
  avg_respiration: number | null;
};

export type Insight = { id: string; level: "good" | "info" | "warn"; title: string; detail: string; numbers: Record<string, number | string> };

export type Job = { id: number; kind: string; status: string; detail: string | null; progress: number | null; created_at: string };

/** Everything recorded for one calendar day. */
export type DayInfo = { activities: Activity[]; daily?: Daily; sleep?: SleepRow };
