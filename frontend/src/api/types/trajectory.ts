// Domain response types for the Studio API; re-exported by ../types.ts.
import type { PreviewTarget } from "./motion-task";

export interface Lease {
  lease_id: string;
  session_id: string;
  acquired_at: string;
  expires_at: string;
  ttl_s: number;
}

export interface CommandRecord {
  command_id: string;
  session_id: string;
  status: string;
  targets: PreviewTarget[];
  created_at: string;
  updated_at: string;
  error_code: string | null;
  details: Record<string, unknown>;
  stage_history: Array<{ stage: string; at: string; error_code?: string | null; details?: Record<string, unknown> }>;
}

export interface StopResult {
  state: string;
  command_id: string;
  detail: string;
  evidence: string;
  requested_at: string;
  observed_at: string | null;
  storage_error: Record<string, unknown> | null;
}

export interface ProbeResult {
  truth: string;
  note: string;
  results: Array<{
    joint: string;
    servo_id: number;
    ok: boolean;
    raw_position: number | null;
    position_rad: number | null;
    duration_ms: number;
    truth: string;
    error: string | null;
  }>;
}

export interface BatteryState {
  available: boolean;
  voltage_mv: number | null;
  voltage_v: number | null;
  percent_estimate: number | null;
  cell_count: number;
  status: string;
  truth: string;
  validity: string;
  source: string;
  topic: string;
  received_at: string | null;
  sample_age_ms: number | null;
  notes: string[];
}

export interface CameraStatus {
  available: boolean;
  truth: string;
  validity: string;
  source: string;
  topic: string;
  width: number | null;
  height: number | null;
  encoding: string | null;
  fps: number | null;
  last_frame_at: string | null;
  sample_age_ms: number | null;
  frame_count: number;
  notes: string[];
}

export interface Peripherals {
  battery: BatteryState;
  camera: CameraStatus;
  aux_camera: CameraStatus;
}

export interface TargetPayload {
  joint: string;
  target_rad: number;
  duration_s: number;
}

export interface TrajectoryPoint {
  t_s: number;
  positions: number[];
  velocities?: number[];
}

export interface TrajectoryStream {
  truth: string;
  time_offset_s: number;
  source: string;
  points: TrajectoryPoint[];
}

export interface TrajectoryExecutor {
  status: string;
  detail: string;
  truth: string;
}

export interface TrajectoryDataset {
  schema_version: number;
  name: string;
  description: string;
  timebase: string;
  joint_names: string[];
  planned: TrajectoryStream;
  commanded: TrajectoryStream;
  feedback: TrajectoryStream;
  executor: TrajectoryExecutor | null;
  metadata: Record<string, unknown>;
}

export interface JointErrorMetrics {
  max_abs_error_rad: number;
  rmse_rad: number;
  mean_abs_error_rad: number;
  final_error_rad: number;
}

export interface TrajectoryAggregateMetrics {
  max_abs_error_rad: number;
  rmse_rad: number;
  mean_abs_error_rad: number;
  max_abs_final_error_rad: number;
}

export interface TrajectoryComparison {
  available: boolean;
  reason: string | null;
  reference_stream: string;
  sample_stream: string;
  sample_truth: string;
  samples_compared: number;
  overlap_start_s?: number;
  overlap_end_s?: number;
  per_joint: Record<string, JointErrorMetrics>;
  aggregate: TrajectoryAggregateMetrics | null;
  note?: string;
}

export interface StreamQuality {
  truth: string;
  time_offset_s: number;
  samples: number;
  start_s: number;
  end_s: number;
  duration_s: number;
  median_interval_s: number | null;
  mean_interval_s: number | null;
  effective_rate_hz: number | null;
  max_gap_s: number | null;
  gaps_over_1_5x_median: number;
  dropout_ratio: number | null;
  interval_jitter_ms: number | null;
}

export interface TrajectoryAnalysis {
  schema_version: number;
  analysis_version: string;
  dataset_sha256: string;
  joint_names: string[];
  timebase: string;
  sampling_quality: {
    planned: StreamQuality;
    commanded: StreamQuality;
    feedback: StreamQuality;
  };
  command_fidelity: TrajectoryComparison;
  tracking: TrajectoryComparison;
  executor: TrajectoryExecutor | null;
  notes: string[];
}

export interface TrajectorySummary {
  trajectory_id: string;
  created_at: string;
  name: string;
  source: string;
  schema_version: number;
  dataset_sha256: string;
  analysis_version: string;
  joint_names: string[];
  planned_samples: number;
  commanded_samples: number;
  feedback_samples: number;
  feedback_truth: string;
  duration_s: number;
  tracking_available: boolean;
  tracking_reason?: string | null;
}

export interface TrajectoryRecord extends TrajectorySummary {
  dataset: TrajectoryDataset;
  analysis: TrajectoryAnalysis;
  duplicate?: boolean;
  storage_error?: Record<string, unknown> | null;
}

export interface TrajectoryList {
  items: TrajectorySummary[];
  schema_version: number;
}

export interface TrajectoryRecompute {
  trajectory_id: string;
  analysis_version: string;
  stored_analysis_version: string;
  matches_stored: boolean;
  analysis: TrajectoryAnalysis;
}
