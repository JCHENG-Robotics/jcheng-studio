// Domain response types for the Studio API; re-exported by ../types.ts.
import type { GripperState } from "./core";
import type { TargetPayload } from "./trajectory";

export interface ValidationIssue {
  code: string;
  message: string;
  joint: string | null;
  details: Record<string, unknown>;
}

export interface PreviewTarget {
  joint: string;
  servo_id: number;
  from_rad: number;
  target_rad: number;
  delta_rad: number;
  duration_s: number;
  target_raw: number;
  limit_min_rad: number;
  limit_max_rad: number;
  limit_verified: boolean;
  limit_source: string;
  completion?: string;
}

export interface PoseCheck {
  ok: boolean;
  tcp_m: number[] | null;
  table_clearance_m: number | null;
  samples: number;
  start_tcp_m: number[] | null;
  start_table_clearance_m: number | null;
  start_compliant: boolean;
  violations: Array<{
    code: string;
    message: string;
    joint: string | null;
    details: Record<string, unknown>;
  }>;
  warning?: string;
}

export interface PreviewResult {
  command_id: string;
  session_id: string;
  valid: boolean;
  targets: PreviewTarget[];
  errors: ValidationIssue[];
  warnings: ValidationIssue[];
  preview_token: string | null;
  expires_at: string | null;
  mapping_version: string;
  evaluated_at: string;
  pose?: PoseCheck | null;
}

export interface MotionPreset {
  id: string;
  label: string;
  label_en: string;
  joints: Record<string, number>;
  target_raw: Record<string, number | null>;
  verified_on_hardware: boolean;
  source: string;
  limit_ok: boolean;
  bad_limits: string[];
  pose_check: PoseCheck | null;
}

export interface MotionPresetList {
  schema_version: number;
  generated_at: string;
  scope: string;
  available: boolean;
  contract: Record<string, unknown> | null;
  presets: MotionPreset[];
  current: {
    joints: Record<string, number>;
    gripper: GripperState | null;
    tcp_m: number[] | null;
    measured: boolean;
    source: string;
  };
  gate_error: string[] | null;
}

export interface PreviewProfile {
  vmax_rad_s: number;
  amax_rad_s2: number;
  dt_s?: number;
}

export interface TaskCommand {
  kind: "pose" | "grip";
  label: string;
  joints?: Record<string, number>;
  from_joints?: Record<string, number>;
  targets?: TargetPayload[];
  duration_s: number;
  profile?: PreviewProfile & { segments?: number; total_s?: number };
  target_rad?: number;
  from_rad?: number;
  target_raw?: number | Record<string, number | null> | null;
  pose_check?: PoseCheck | null;
  fast?: boolean;
}

export interface TaskStep {
  kind: "pose" | "grip" | "mixed" | "verify";
  label: string;
  commands: TaskCommand[];
  duration_s: number;
  detail?: string;
  status: string;
}

export interface TaskIssue {
  label?: string;
  code: string;
  message: string;
  joint?: string | null;
}

export interface TaskFit {
  joints: number[];
  tcp: number[];
  target: number[];
  residual_mm: number[];
  xy_error_mm: number;
  reach_limited: boolean;
  j4_source?: "form" | string;
  j4_fit_rad?: number | null;
}

export type TaskFormMode = "task" | "pose" | "refused";

export interface TaskForm {
  form_id: string;
  label: string;
  label_en: string;
  mode: TaskFormMode;
  reason: string;
  size_text: string;
  top_height_mm: number | null;
  close_register: number | null;
  grasp_j2: number | null;
  grasp_j3: number | null;
  grasp_j4: number | null;
  grasp_j5: number | null;
  preclose_rad: number | null;
  grip_rad: number | null;
  correction_mm: number[] | null;
  base_point_m: number[] | null;
  base_tolerance_m: number;
  recorded_pose: Record<string, number> | null;
  notes: string;
  catalog: string;
}

export interface TaskApproach {
  kind: string;
  vx: number;
  vy: number;
  duty: number;
  duration_s: number;
  nominal_travel_mm: number;
  travel_m: number;
  forward_mm: number;
  left_mm: number;
  point_m: number[];
  target_point_m: number[];
}

export interface TaskPlan {
  schema_version: number;
  valid: boolean;
  errors: TaskIssue[];
  warnings: TaskIssue[];
  simulated: boolean;
  form?: TaskForm | null;
  form_id?: string | null;
  point?: number[];
  target?: number[];
  correction_mm?: number[];
  preclose_rad?: number;
  grip_rad?: number;
  grasp_j2?: number;
  grasp_j3?: number;
  grasp_j4?: number | null;
  grasp_j5?: number;
  fit?: TaskFit | null;
  grasp_joints?: Record<string, number>;
  approach_joints?: Record<string, number>;
  pre_grasp_joints?: Record<string, number>;
  view_joints?: Record<string, number>;
  lift_joints?: Record<string, number>;
  view_preset?: string;
  lift_preset?: string;
  start_joints?: Record<string, number>;
  start_gripper_rad?: number;
  source?: string;
  locate?: Record<string, unknown>;
  hand_eye?: Record<string, unknown>;
  steps: TaskStep[];
  plan_id?: string | null;
  generated_at?: string;
  cloud?: Record<string, unknown>;
  current_joints?: Record<string, number>;
  approach?: TaskApproach | null;
  fast?: Record<string, unknown> | null;
}

export interface TaskVerify {
  held: boolean | null;
  verified: boolean;
  simulated: boolean;
  code?: string;
  message?: string;
  warning?: string | null;
  point?: number[];
  clusters?: number;
  report?: Record<string, unknown>;
  source?: string;
}
