// Domain response types for the Studio API; re-exported by ../types.ts.
export type Mode = "mock" | "hardware";
export type SourceLabel = "LIVE" | "SIMULATION" | "REPLAY";

/** Capability registry status. The list shape is fixed; only this changes. */
export type CapabilityStatus =
  | "available"
  | "read_only"
  | "degraded"
  | "not_configured"
  | "blocked"
  | "offline";

export interface CapabilityFeature {
  id: string;
  title: string;
  route: string;
  category: string;
  description: string;
  status: CapabilityStatus;
  detail: string;
}

export interface CapabilitiesPayload {
  schema_version: number;
  generated_at: string;
  mode: Mode;
  demo: boolean;
  source_label: SourceLabel;
  features: CapabilityFeature[];
  summary: Record<CapabilityStatus, number>;
}

export interface Capabilities {
  hardware_motion: boolean;
  hardware_read: boolean;
  mock_faults: boolean;
  replay: boolean;
  min_duration_s: number;
  max_duration_s: number;
  max_step_rad: number;
  supervised_motion: boolean;
  single_joint_only: boolean;
  motion_mode: string;
  motion_scope: string;
  max_velocity_rad_s: number | null;
  gripper_control: boolean;
  pose_gate: boolean;
}

export interface GripperState {
  joint: string;
  servo_id: number;
  available: boolean;
  target_rad: number | null;
  target_raw: number | null;
  position_rad: number | null;
  raw_position: number | null;
  truth: string;
  validity: string;
  sample_age_ms: number | null;
  source: string;
  min_rad: number;
  max_rad: number;
  open_raw: number;
  close_raw: number;
  measured_min_raw: number;
  measured_max_raw: number;
  completion: string;
  notes: string[];
}

export interface JointState {
  name: string;
  servo_id: number;
  target_rad: number | null;
  target_raw: number | null;
  position_rad: number | null;
  raw_position: number | null;
  truth: string;
  validity: string;
  sample_age_ms: number | null;
  source: string;
  limit_min_rad: number;
  limit_max_rad: number;
  limit_verified: boolean;
}

export interface Fault {
  fault_id: string;
  level: string;
  code: string;
  message: string;
  source: string;
  first_seen: string;
  last_seen: string;
  remediation: string;
  details: Record<string, unknown>;
}

export interface RobotState {
  robot_id: string;
  mode: Mode;
  connection_state: string;
  source_label: SourceLabel;
  control_owner: string | null;
  received_at: string;
  monotonic_ms: number;
  ros_time_ns: number | null;
  joints: JointState[];
  faults: Fault[];
  mapping_version: string;
  limit_version: string;
  mapping_verified: boolean;
  capabilities: Capabilities;
  stop_state: string | null;
  last_command_id: string | null;
  gripper: GripperState | null;
}

export interface SegmentStatus {
  name: string;
  state: string;
  detail: string;
  evidence: string;
}

export interface ConnectionReport {
  segments: SegmentStatus[];
  serial_available: boolean;
  driver_online: boolean;
  gateway_online: boolean;
  feedback_fresh: boolean;
  notes: string[];
}

export interface SafetyCheck {
  check_id: string;
  label: string;
  passed: boolean;
  blocking: boolean;
  detail: string;
  severity: string;
}

export interface SafetyReport {
  ready: boolean;
  checks: SafetyCheck[];
  blockers: string[];
  warnings: string[];
  mode: Mode;
  generated_at: string;
}

export interface MappingJoint {
  name: string;
  servo_id: number;
  init_raw: number;
  min_raw: number;
  max_raw: number;
  direction: number;
  radians_per_tick: number;
  min_rad: number;
  max_rad: number;
  limit_source: string;
  verified: boolean;
}

export interface MappingInfo {
  schema_version: number;
  mapping_version: string;
  source: string;
  verified: boolean;
  verification_status: string;
  radians_per_tick: number;
  mapping_hash: string;
  joints: MappingJoint[];
  excluded: Array<Record<string, unknown>>;
  safety: Record<string, number>;
}

export interface KnownDefect {
  id: string;
  summary: string;
  source: string;
  impact: string;
}

export interface MockFault {
  kind: string;
  code: string;
  level: string;
  joint: string | null;
}

export interface Diagnostics {
  mode: Mode;
  connection: ConnectionReport;
  mapping: MappingInfo;
  safety: SafetyReport;
  capabilities: Capabilities;
  known_defects: KnownDefect[];
  probe_available: boolean;
  environment: Record<string, unknown>;
  mock_faults: MockFault[];
  storage_error: string | null;
}
