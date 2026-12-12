export type SportType = 'running' | 'strength_training' | 'rest';
export type PlanDayStatus = 'done' | 'partial' | 'missed' | 'pending' | 'rest';
export type WarningSeverity = 'critical' | 'warning';
export type WarningCode =
  | 'sync_stale'
  | 'sync_failed'
  | 'hrv_status'
  | 'hrv_below_baseline'
  | 'sleep_consecutive_low'
  | 'sleep_poor'
  | 'resting_hr_elevated'
  | 'body_battery_low';

export type TimeWindowDays = 7 | 30 | 90;
export type TrainingWeekWindow = 4 | 12 | 26 | TimeWindowDays;
export type HealthDayWindow = TimeWindowDays;

export interface SyncStatusResponse {
  is_syncing: boolean;
  last_sync_started_at: string | null;
  last_sync_finished_at: string | null;
  last_sync_status: string | null;
  activities_synced: number;
  health_days_synced: number;
  error_message: string | null;
  timezone: string;
}

export interface SyncResultResponse {
  run_id: number;
  days_synced: number;
  activities_synced: number;
  health_days_synced: number;
  gear_synced?: number;
  planned_workouts_synced?: number;
  start_date: string;
  end_date: string;
}

export interface StammdatenItem {
  category: string;
  parameter: string;
  value: string;
  unit_or_range?: string | null;
  reference_note?: string | null;
}

export interface StammdatenResponse {
  items: StammdatenItem[];
  updated_at: string | null;
}

export interface CompletedWorkoutItem {
  activity_id: number;
  activity_name: string;
  sport_type: string;
  start_time_local: string;
  date_local: string;
  duration_min: number;
  distance_km: number;
  avg_pace_sec_per_km?: number | null;
  avg_pace_min_per_km?: string | null;
  avg_cadence_spm?: number | null;
  max_cadence_spm?: number | null;
  avg_stride_m?: number | null;
  avg_power_w?: number | null;
  norm_power_w?: number | null;
  avg_gct_ms?: number | null;
  avg_vertical_oscillation_cm?: number | null;
  avg_vertical_ratio_pct?: number | null;
  vo2_max?: number | null;
  training_effect_label?: string | null;
  total_sets?: number | null;
  total_reps?: number | null;
  hr_zone_1_min?: number;
  hr_zone_2_min?: number;
  hr_zone_3_min?: number;
  hr_zone_4_min?: number;
  hr_zone_5_min?: number;
  elevation_gain_m?: number | null;
  aerobic_te?: number | null;
  anaerobic_te?: number | null;
  steps?: number | null;
  avg_hr: number | null;
  max_hr: number | null;
  calories: number | null;
  training_load: number | null;
}

export interface WeeklyTrainingPoint {
  iso_week_label: string;
  week_start: string;
  week_end: string;
  running_km: number;
  strength_minutes: number;
  workout_count: number;
  training_load?: number;
  hr_zone_1_min?: number;
  hr_zone_2_min?: number;
  hr_zone_3_min?: number;
  hr_zone_4_min?: number;
  hr_zone_5_min?: number;
}

export interface Vo2MaxPoint {
  date: string;
  vo2_max: number;
  sport_type: string;
}

export interface RacePredictionItem {
  distance_key: string;
  label: string;
  distance_km: number;
  predicted_seconds: number;
  predicted_time_label: string;
  predicted_pace_min_per_km: string;
}

export interface RacePredictionsSummary {
  as_of_date: string | null;
  vo2_max_used: number | null;
  source: string;
  items: RacePredictionItem[];
}

export interface HrZoneWindowItem {
  zone: number;
  label: string;
  bpm_range: string;
  minutes: number;
  percentage: number;
  target_percentage: number;
}

export interface GearItem {
  gear_uuid: string;
  display_name: string;
  gear_type: string;
  brand?: string | null;
  model?: string | null;
  status: string;
  date_begin?: string | null;
  total_distance_km: number;
  max_distance_km?: number | null;
  usage_pct?: number | null;
  remaining_km?: number | null;
  total_activities: number;
  is_default_running: boolean;
}

export interface TrainingDashboardResponse {
  reference_date: string;
  days_requested?: number;
  window_start?: string;
  window_end?: string;
  ran_km_window?: number;
  strength_minutes_window?: number;
  completed_workouts_window?: number;
  window_activities?: CompletedWorkoutItem[];
  current_week_start: string;
  current_week_end: string;
  ran_km_this_week: number;
  strength_minutes_this_week: number;
  completed_workouts_this_week: number;
  current_week_activities: CompletedWorkoutItem[];
  weekly_series: WeeklyTrainingPoint[];
  vo2_max_latest?: number | null;
  vo2_max_delta?: number | null;
  vo2_max_series?: Vo2MaxPoint[];
  race_predictions?: RacePredictionsSummary | null;
  hr_zones_window?: HrZoneWindowItem[];
  gear?: GearItem[];
}

export interface PlanDayItem {
  date: string;
  sport_type: SportType;
  workout_title: string;
  focus: string | null;
  goal_km: number | null;
  goal_duration_min: number | null;
  hr_goal_label: string | null;
  hr_min: number | null;
  hr_max: number | null;
  actual_km: number | null;
  actual_duration_min: number | null;
  actual_avg_hr: number | null;
  actual_max_hr: number | null;
  actual_pace_min_per_km?: string | null;
  actual_cadence_spm?: number | null;
  actual_stride_m?: number | null;
  actual_power_w?: number | null;
  actual_training_load?: number | null;
  actual_aerobic_te?: number | null;
  actual_anaerobic_te?: number | null;
  actual_calories?: number | null;
  rpe?: number | null;
  notes?: string | null;
  garmin_workout_id: number | null;
  garmin_schedule_id: number | null;
  status: PlanDayStatus;
}

export interface TrainingPlanResponse {
  has_active_plan: boolean;
  plan_id: number | null;
  name: string | null;
  start_date: string | null;
  end_date: string | null;
  notes: string | null;
  updated_at: string | null;
  days: PlanDayItem[];
  stammdaten?: StammdatenItem[];
}

export interface PlanSyncResponse {
  uploaded_workouts: number;
}

export interface HealthWarning {
  code: WarningCode;
  severity: WarningSeverity;
  title: string;
  metric: string;
  observed_value: string;
  baseline_or_threshold: string;
  description: string;
  date: string | null;
}

export interface HealthKpiSummary {
  hrv_nightly_avg: number | null;
  hrv_weekly_avg: number | null;
  hrv_baseline_low: number | null;
  hrv_baseline_high: number | null;
  hrv_status: string | null;
  sleep_score: number | null;
  sleep_qualifier: string | null;
  sleep_total_min: number | null;
  resting_hr: number | null;
  resting_hr_30d_mean: number | null;
  body_battery_high: number | null;
  body_battery_low: number | null;
  body_battery_charged?: number | null;
  body_battery_drained?: number | null;
  stress_avg: number | null;
  training_readiness_score: number | null;
  training_readiness_level: string | null;
  acute_load?: number | null;
  recovery_time_hours?: number | null;
  acwr_status?: string | null;
  acwr_percent?: number | null;
  readiness_feedback?: string | null;
  intensity_minutes?: number | null;
  intensity_minutes_goal?: number | null;
  spo2_avg: number | null;
  respiration_avg: number | null;
  steps: number | null;
}

export interface DailyHealthPoint {
  date: string;
  sleep_score: number | null;
  sleep_qualifier: string | null;
  sleep_total_min: number | null;
  sleep_deep_min: number | null;
  sleep_light_min: number | null;
  sleep_rem_min: number | null;
  sleep_awake_min: number | null;
  hrv_nightly_avg: number | null;
  hrv_weekly_avg: number | null;
  hrv_baseline_low: number | null;
  hrv_baseline_high: number | null;
  hrv_status: string | null;
  resting_hr: number | null;
  min_hr: number | null;
  max_hr: number | null;
  stress_avg: number | null;
  stress_max: number | null;
  body_battery_high: number | null;
  body_battery_low: number | null;
  body_battery_charged?: number | null;
  body_battery_drained?: number | null;
  spo2_avg: number | null;
  respiration_avg: number | null;
  steps: number | null;
  training_readiness_score: number | null;
  training_readiness_level: string | null;
  acute_load?: number | null;
  recovery_time_hours?: number | null;
  acwr_status?: string | null;
  acwr_percent?: number | null;
  readiness_feedback?: string | null;
  intensity_minutes?: number | null;
  active_calories?: number | null;
}

export interface HealthDashboardResponse {
  days_requested: number;
  latest_date: string | null;
  warnings: HealthWarning[];
  kpis: HealthKpiSummary;
  series: DailyHealthPoint[];
}
