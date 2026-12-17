// Domain response types for the Studio API; re-exported by ../types.ts.
import type { IntentValidation, IntentMotionResult } from "./gateway-session";

// ---------------------------------------------------------------------------
// Operator-side PiPER capture service (relayed by the Studio over HTTP)
// ---------------------------------------------------------------------------

export interface CaptureConversion {
  state: "idle" | "running" | "done" | "failed" | string;
  progress?: number | null;
  message?: string | null;
  output?: string | null;
  batch?: string;
}

export interface CaptureProgress {
  active: boolean;
  phase?: string;
  detail?: string;
  done?: number;
  total?: number;
  elapsed_s?: number;
}

export type CaptureDatasetKind = "observation" | "dual";

export interface AgxOperatorStatus {
  native_available: boolean;
  reported_manual_ready: boolean | null;
  physical_estop: boolean | null;
  domains: Record<string, string | null>;
  observed_at?: string;
  core_running?: boolean | null;
  software_estop?: "NORMAL" | "LATCHED" | "RESET_READY" | null;
  motion_blocked?: boolean | null;
  domain_status?: Record<string, {
    connected: boolean | null;
    enabled: boolean | null;
    fault: boolean | null;
    feedback_age_ns: number | null;
    detail: string | null;
  }>;
  chassis_policy_disabled?: boolean | null;
  chassis_configured?: boolean | null;
}

export interface AgxNrpStatus {
  workbench_url: string;
  connected: boolean;
  stale: boolean;
  as_of: string | null;
  reason?: string | null;
  software_estop: "NORMAL" | "LATCHED" | "RESET_READY" | null;
  physical_estop: boolean | null;
  motion_blocked: boolean | null;
  episode_state: string | null;
}

export interface CaptureStatus {
  imu?: { accel?: number[]; gyro?: number[] } | null;
  teleop?: { ready: boolean; state: string };
  dataset_kind?: CaptureDatasetKind | null;
  ok: boolean;
  connected: boolean;
  mode: string | null;
  recording?: boolean;
  task?: string | null;
  episodes?: number | { index: number; task: string; frames: number; seconds?: number }[];
  episode_count?: number;
  episode_index?: number;
  frames?: number;
  elapsed_s?: number;
  fps?: number;
  loop_hz?: number;
  loop_jitter_ms?: number;
  loop_worst_ms?: number;
  preview_enabled?: boolean;
  progress?: CaptureProgress | null;
  problems?: string[];
  error?: string | null;
  dataset?: string | null;
  cameras?: string[];
  conversion?: CaptureConversion | null;
  conversion_supported?: boolean;
  next_batch_ready?: boolean;
}

export interface CaptureEpisodeQuality {
  status?: string;
  note?: string | null;
}

export interface CaptureEpisode {
  dataset_kind?: CaptureDatasetKind;
  accepted_teleop_events?: number | null;
  index: number;
  task: string;
  frames: number;
  duration_s?: number | null;
  excluded?: boolean;
  note?: string | null;
  saved_at?: string | null;
  episode_id?: string | null;
  revision?: string;
  quality?: CaptureEpisodeQuality | string | null;
  export_manifest?: string | null;
}

export interface CaptureTasks {
  ok: boolean;
  tasks: string[];
}

export interface CaptureEpisodesPayload {
  ok: boolean;
  editable?: boolean;
  episodes: CaptureEpisode[];
}

export interface CaptureEpisodePayload {
  ok: boolean;
  episode: CaptureEpisode;
}

// PiPER X replay (system /v1 gateway; the Studio forwards intent only).
export interface PiperReplayState {
  joint_names: string[];
  positions: number[];
  fresh: boolean;
  truth?: string;
  verification?: string;
  profile_hash?: string;
}

export interface PiperReplaySafety {
  state: string;
  stop_latched: boolean;
  violation_codes?: string[];
  violations?: string[];
}

export interface PiperReplayStatus {
  enabled: boolean;
  configured: boolean;
  reachable: boolean;
  authenticated?: boolean;
  contract_compatible?: boolean;
  telemetry_fresh?: boolean;
  motion_admissible?: boolean;
  ready: boolean;
  health_status?: string;
  contract?: Record<string, unknown>;
  contract_hash?: string;
  profile_hash?: string;
  state?: PiperReplayState;
  state_age_s?: number | null;
  safety?: PiperReplaySafety;
  capture_state?: string;
  capture_connected?: boolean;
  capture_absence_policy?: string;
  capture_absence_attested?: boolean;
  capture_mode?: string | null;
  capture_last_valid_at?: string | null;
  capture_state_age_s?: number | null;
  capture_error?: { code: string; message: string } | null;
  blocking_reasons?: Array<{ code: string; message: string }>;
  operations_unresolved?: PiperOperation[];
  operations_store_error?: string | null;
  storage_error?: string | null;
  trajectory_dir?: string;
  error?: { code: string; message: string; status?: number | null };
}

export interface PiperOperation {
  operation_id: string;
  device_id: string;
  trajectory_id: string;
  points_sha256: string;
  contract_hash: string;
  profile_hash: string;
  state: string;
  unresolved: boolean;
  reason_code?: string | null;
  message?: string | null;
  result?: Record<string, unknown> | null;
  recovery?: Record<string, unknown>;
  has_lease: boolean;
  created_at: string;
  updated_at: string;
}

export interface PiperOperationList {
  items: PiperOperation[];
  count: number;
  unresolved_count: number;
}

export interface PiperReplayTrajectorySummary {
  id: string;
  name?: string;
  valid: boolean;
  point_count?: number;
  duration_s?: number;
  source?: {
    kind?: string;
    dataset?: string;
    episode?: number | null;
    task?: string;
    unit?: string;
  };
  points_sha256?: string;
  error?: string;
}

export interface PiperReplayTrajectories {
  directory: string;
  count: number;
  items: PiperReplayTrajectorySummary[];
}

export interface PiperReplayValidation {
  approved: boolean;
  device_id?: string;
  trajectory: {
    id: string;
    point_count: number;
    duration_s: number;
    points_sha256?: string;
    source?: Record<string, unknown>;
  };
  validation: IntentValidation;
  preview_token: string;
  confirm_phrase: string;
  expires_at: string;
  contract_hash?: string;
  profile_hash?: string;
  lease?: { auto: boolean; holder: string };
}

export interface PiperReplayExecuteResult {
  duplicate?: boolean;
  operation_id?: string;
  state?: string;
  unresolved?: boolean;
  trajectory_id: string;
  points_sha256?: string;
  lease?: { auto: boolean; holder: string };
  result: IntentMotionResult | null;
  audit_incomplete?: boolean;
  message?: string;
}

export interface DataCollectionDataset {
  id: string;
  platform_id: string;
  scene_id: string;
  format: string;
  source?: string;
  episodes: number;
  frames: number;
  fps?: number;
  tasks: string[];
  location: string;
  quality: string;
  note?: string;
  available?: boolean;
}

export interface DataCollectionScene {
  scene_id: string;
  platform_id: string;
  title: string;
  description: string;
  cameras?: string[];
}

export interface DataCollectionDevice {
  platform_id: string;
  display_name: string;
  kind: string;
  components?: Array<Record<string, unknown>>;
  hosts?: string[];
  data_status?: string;
  note?: string;
}

export interface DataCollectionPayload {
  schema: string;
  generated_at: string;
  authority: Record<string, string>;
  summary: {
    devices: number;
    datasets: number;
    episodes: number;
    frames: number;
    formats: string[];
    episodes_unique_estimate?: number;
    frames_unique_estimate?: number;
    datasets_available?: number;
  };
  devices: DataCollectionDevice[];
  scenes: DataCollectionScene[];
  datasets: DataCollectionDataset[];
  notes?: string[];
}

export interface PiperFeedback {
  unit: string;
  interface: string;
  fresh: boolean;
  age_ms: number | null;
  joints_deg: Record<string, number>;
  controller: {
    ctrl_mode: number;
    name: string;
    motion_status: number;
    mode_feed: number;
    fault: boolean;
    err_code: number;
    joint_limit_bits: number;
    joint_comm_bits: number;
  } | null;
  gripper: { position_raw: number; effort_raw: number; status_code: number } | null;
}
