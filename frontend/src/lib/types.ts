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
  trend: { day: string; steps?: number; resting_hr?: number; stress_avg?: number; body_battery_high?: number; sleep_h?: number; sleep_score?: number; hrv?: number; distance_km?: number; intensity_min?: number; vo2max?: number }[];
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
  /** True when Garmin sent the stage timeline, which only the night detail carries. */
  has_stages?: boolean;
};

export type SleepStage = "deep" | "light" | "rem" | "awake";
export type StageSpan = { start: string; end: string; stage: SleepStage };

/** One night from /api/sleep/night/{day}. `usual` averages the 14 nights before it. */
export type SleepNight = {
  night: SleepRow;
  stages: StageSpan[];
  hr: { hour: string; bpm: number }[];
  hrv: { last_night_avg: number | null; last_night_5min_high: number | null; status: string | null } | null;
  resting_hr: number | null;
  usual: {
    nights: number;
    duration_s: number | null;
    deep_s: number | null;
    light_s: number | null;
    rem_s: number | null;
    awake_s: number | null;
    score: number | null;
    hrv: number | null;
    resting_hr: number | null;
  };
  older: string | null;
  newer: string | null;
};

export type Insight = { id: string; level: "good" | "info" | "warn"; title: string; detail: string; numbers: Record<string, number | string> };

export type Job = { id: number; kind: string; status: string; detail: string | null; progress: number | null; created_at: string };

/** Everything recorded for one calendar day. */
export type DayInfo = { activities: Activity[]; daily?: Daily; sleep?: SleepRow };

export type TrainingLoad = {
  as_of: string;
  week: number;
  usual_week: number | null;
  ratio: number | null;
  status: "low" | "steady" | "rising" | "high" | null;
  activities_without_hr: number;
  trend: { day: string; week: number; usual_week: number | null }[];
};

export type RecordRow = {
  distance_m: number;
  efforts: { seconds: number; activity_id: number; name: string | null; activity_type: string; day: string }[];
};

export type Goal = {
  id: number;
  kind: "run_time" | "run_distance";
  distance_m: number;
  target_s: number | null;
  start_day: string;
  deadline: string;
  days_left: number;
  status: "active" | "achieved" | "missed";
  /** Seconds for a time goal, metres for a distance goal. */
  best: number | null;
  best_activity_id: number | null;
};

export type JournalEntry = { day: string; tags: string[]; note: string };

export type TagEffect = {
  tag: string;
  days: number;
  metrics: { metric: "sleep_score" | "sleep_h" | "hrv" | "resting_hr"; with_tag: number; without: number; nights_with: number; nights_without: number }[];
};
