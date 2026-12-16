// Domain response types for the Studio API; re-exported by ../types.ts.
import type { Mode, SourceLabel } from "./core";
import type { GatewayV1Issue } from "./gateway-session";
import type { CameraStatus } from "./trajectory";

export interface VisualFrame {
  name: string;
  parent: string | null;
  parent_joint: string | null;
  position_m: [number, number, number];
  rotation: number[];
  source: string;
  nominal: boolean;
  is_camera: boolean;
  optical?: boolean;
  calibration_version?: string;
  truth?: string;
}

export interface VisualJoint {
  name: string;
  type: string;
  position_rad: number | null;
  position_source: string;
  truth: string;
  lower_rad: number | null;
  upper_rad: number | null;
  urdf_lower_rad: number | null;
  urdf_upper_rad: number | null;
  velocity_limit: number | null;
  limit_source: string;
  verified: boolean;
  within_limits: boolean | null;
  mimic_of: string | null;
  mimic_multiplier: number | null;
}

export interface VisualCameraCalibration {
  available: boolean;
  parent_link: string | null;
  frame: string;
  body_frame: string;
  calibration_version: string;
  calibration_source: string;
  truth: string;
  translation_m: number[];
  rpy_deg: number[];
  notes: string[];
}

export interface VisualCamera extends CameraStatus {
  snapshot_url: string;
  frame: string | null;
  optical_frame: string | null;
  calibration: VisualCameraCalibration;
  warnings: string[];
  tf_status?: string;
  tf_frames?: string[];
}

export interface VisualSnapshot {
  schema_version: number;
  generated_at: string;
  mode: Mode;
  source_label: SourceLabel;
  robot_id: string;
  urdf: {
    available: boolean;
    path: string;
    sha256: string | null;
    robot_name: string | null;
    verified: boolean;
    links: number;
    joints: number;
    source_note: string;
    warnings?: string[];
  };
  tf: {
    status: string;
    source: string;
    live: boolean;
    truth: string;
    joint_truth: string;
    max_sample_age_ms: number | null;
    gateway_status?: string | null;
    dynamic_edges?: number;
    static_edges?: number;
    max_tf_age_ms?: number | null;
    frames: VisualFrame[];
    camera_frame: VisualFrame | null;
    warnings: string[];
  };
  joints: VisualJoint[];
  camera: VisualCamera;
  warnings: string[];
}

export interface CameraReference {
  reference_id: string;
  created_at: string;
  mode: string;
  source_label: string;
  truth: string;
  camera_topic: string;
  width: number | null;
  height: number | null;
  encoding: string | null;
  fps: number | null;
  frame_at: string | null;
  sample_age_ms: number | null;
  calibration_version: string;
  calibration_source: string;
  tf_status: string;
  tf_source: string;
  note: string;
  snapshot_url: string;
  schema_version: number;
}

export interface CameraReferenceList {
  items: CameraReference[];
  schema_version: number;
}

/** M5: read-only teleop status proxy. A stale/missing payload is degraded. */
export interface TeleopStatusProbe {
  configured: boolean;
  reachable: boolean;
  valid: boolean;
  stale: boolean;
  degraded: boolean;
  phase: string | null;
  input_age_ms: number | null;
  deadman: boolean | null;
  mode: string | null;
  profile_id: string | null;
  profile_hash: string | null;
  contract_hash: string | null;
  lease_ref: string | null;
  capture: Record<string, unknown>;
  payload: Record<string, unknown>;
  latency_ms: number | null;
  errors: GatewayV1Issue[];
}

export interface SystemStopResult {
  requested: boolean;
  accepted: boolean;
  latency_ms: number | null;
  status_code: number | null;
  result?: Record<string, unknown>;
  error?: { code: string; message: string };
  storage_error?: Record<string, unknown> | null;
  device_id?: string;
  stop_requested?: boolean;
  physical_confirmation?: "unverified" | string;
  layers?: {
    requested: boolean;
    gateway_accepted: boolean;
    physical_validated: boolean;
  };
  audit_incomplete?: boolean;
}
