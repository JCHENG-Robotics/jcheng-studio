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

export interface GatewayV1Issue {
  code: string;
  message: string;
  status: number | null;
  /** REST issues carry the endpoint; stream issues may omit it. */
  endpoint?: string | null;
}

export interface GatewayV1Status {
  configured: boolean;
  reachable: boolean;
  authenticated: boolean;
  read_only: boolean;
  ready: boolean;
  health_status: string | null;
  contract_hash: string | null;
  contract_match: boolean | null;
  state_fresh: boolean | null;
  state_truth: string | null;
  state_seq: number | null;
  joint_count: number | null;
  battery_voltage: number | null;
  safety_state: string | null;
  stop_latched: boolean | null;
  violation_codes: string[];
  system_version: string | null;
  profile_hash: string | null;
  latency_ms: number | null;
  errors: GatewayV1Issue[];
}

export interface GatewayV1StreamStatus {
  configured: boolean;
  reachable: boolean;
  authenticated: boolean;
  read_only: boolean;
  ready: boolean;
  contract_hash: string | null;
  contract_match: boolean | null;
  state_truth: string | null;
  state_fresh: boolean | null;
  state_seq: number | null;
  joint_count: number | null;
  safety_state: string | null;
  stop_latched: boolean | null;
  message_types: string[];
  latency_ms: number | null;
  errors: GatewayV1Issue[];
}

export interface SessionEvent {
  event_id: string;
  seq: number;
  at: string;
  type: string;
  provenance: string;
  payload: Record<string, unknown>;
}

export interface SessionRecord {
  schema_version: number;
  session_id: string;
  opened_at: string;
  closed_at: string | null;
  operator: string;
  purpose: string;
  studio_version: string;
  studio_commit: string | null;
  contract_hash: string | null;
  gateway_url: string | null;
  robot_profile: string | null;
  calibration: Record<string, unknown>;
  state: string;
  close_reason: string | null;
  actions: unknown[];
  degraded_periods: { from: string; to: string }[];
  events: SessionEvent[];
  record_hash: string | null;
}

export interface SessionExport {
  session_id: string;
  export_path: string;
  record_hash: string;
}

export interface IntentValidation {
  approved: boolean;
  reason_code: string;
  violations: string[];
  report?: Record<string, unknown>;
  validation_id?: string;
  expires_at?: string;
}

export interface IntentMotionResult {
  intent_id: string;
  outcome: string;
  reason_code: string;
  message: string;
  safety: Record<string, unknown>;
  measured_positions: number[];
  bus_verified: boolean;
  calibration_invalidated: boolean;
  completed_at: string;
  evidence_id: string;
}

export interface SessionIntentResult {
  session_id: string;
  validation: IntentValidation;
  result: IntentMotionResult;
  lease?: { auto: boolean; holder: string; released?: boolean | null };
}

export interface SessionSummary {
  schema_version: number;
  session_id: string;
  opened_at: string;
  closed_at: string | null;
  operator: string;
  purpose: string;
  state: string;
  contract_hash: string | null;
  close_reason: string | null;
  record_hash: string | null;
}

export interface SessionAnalysisIntent {
  intent_id: string | null;
  event_type: string;
  at: string | null;
  kind: string | null;
  profile: string | null;
  joint: string | null;
  gripper_joint: string | null;
  commanded_target_rad: number | null;
  command_truth: string | null;
  measurement_truth: string | null;
  measurement_source: string | null;
  gateway_measured_positions: number[] | null;
  measured_joint_rad: number | null;
  delta_rad: number | null;
  delta_truth: string | null;
  measurement_note: string | null;
  validation: IntentValidation | null;
  result: IntentMotionResult | null;
  error: Record<string, unknown> | null;
  lease_id: string | null;
  source: string | null;
  contract: Record<string, unknown> | null;
  status: string;
}

export interface SessionAnalysis {
  schema_version: number;
  session: {
    session_id: string;
    schema_version: number | null;
    operator: string;
    purpose: string;
    state: string;
    opened_at: string;
    closed_at: string | null;
    close_reason: string | null;
    duration_s: number | null;
    record_hash: string | null;
  };
  provenance: {
    studio_version: string | null;
    studio_commit: string | null;
    contract_hash: string | null;
    robot_profile: string | null;
    gateway_url: string | null;
    calibration: Record<string, unknown>;
  };
  summary: {
    intent_count: number;
    completed: number;
    rejected: number;
    aborted: number;
    unknown: number;
    pending: number;
    bus_verified: number;
    max_abs_delta_rad: number | null;
    measured_joint_count: number;
  };
  intents: SessionAnalysisIntent[];
  degraded_periods: { from: string; to: string }[];
  events: SessionEvent[];
  limitations: string[];
}

export interface SessionAnalysisExport {
  session_id: string;
  export_path: string;
  analysis_hash: string;
}

export interface EventRecord {
  seq: number;
  event_id: string;
  command_id: string | null;
  stage: string;
  wall_time: string;
  monotonic_ms: number;
  source: string;
  result: string;
  error_code: string | null;
  details: Record<string, unknown>;
  schema_version: number;
}

export interface EventsPayload {
  items: EventRecord[];
  last_seq: number;
  schema_version: number;
}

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

export type DataOrigin = "hardware" | "simulated";
export type ExperimentStatus = "planned" | "in_progress" | "complete";

export interface SummaryStats {
  n: number;
  mean: number | null;
  std: number | null;
  min: number | null;
  max: number | null;
  ci95_mean: number | null;
}

export interface ExperimentSummary {
  experiment_id: string;
  created_at: string;
  name: string;
  data_origin: DataOrigin;
  operator: string;
  truth: "measured" | "simulated";
  schema_version: number;
  analysis_version: string;
  planned_pairs: number;
  seed: number;
  n_trials: number;
  n_complete_pairs: number;
  n_baseline: number;
  n_intervention: number;
  baseline_success_rate: number | null;
  intervention_success_rate: number | null;
  status: ExperimentStatus;
}

export interface ExperimentProtocol {
  planned_pairs: number;
  seed: number;
  fixtures: string[];
  bootstrap_samples: number;
  confidence: number;
  primary_metric: string;
}

export interface PlanEntry {
  sequence: number;
  pair_id: string;
  trial_order: number;
  method: "baseline" | "intervention";
  fixture: string;
}

export interface ExperimentPlan {
  schema_version: number;
  seed: number;
  n_pairs: number;
  pairs: Array<{ pair_id: string; fixture: string; order: string[] }>;
  entries: PlanEntry[];
}

export interface ExperimentRecord {
  experiment_id: string;
  created_at: string;
  name: string;
  purpose: string;
  data_origin: DataOrigin;
  operator: string;
  robot_id: string;
  hardware_config: string;
  calibration_version: string;
  mapping_version: string;
  stop_rules: string;
  protocol: ExperimentProtocol;
  plan: ExperimentPlan;
  notes: string;
  schema_version: number;
  analysis_version: string;
  signature: string | null;
}

export interface TrialArtifact {
  kind: string;
  path: string;
  note: string;
}

export interface TrialRecord {
  trial_id: string;
  experiment_id: string;
  created_at: string;
  pair_id: string;
  trial_order: number;
  method: "baseline" | "intervention";
  fixture: string;
  grasp_success: boolean;
  continuous_error_mm: number | null;
  rotation_error_deg: number | null;
  failure_code: string | null;
  failure_detail: string;
  duration_s: number | null;
  measurement_source: string;
  trajectory_id: string | null;
  artifacts: TrialArtifact[];
  operator_notes: string;
  target: Record<string, number>;
  truth: "measured" | "simulated";
  schema_version: number;
}

export interface MethodSummary {
  n: number;
  error: SummaryStats;
  rotation_error_deg: SummaryStats;
  duration_s: SummaryStats;
  successes: number;
  success_rate: number | null;
  failure_codes: Record<string, number>;
}

export interface PairedSummary {
  n_pairs: number;
  n_pairs_with_error: number;
  difference_mm: SummaryStats;
  improvement_mm: number | null;
  ci95_difference_mm: { samples: number; seed: number; low: number | null; high: number | null; mean: number | null };
  effect_size_dz: number | null;
  sign_test: { wins: number; losses: number; ties: number; p_value: number };
}

export interface SuccessSummary {
  baseline_rate: number | null;
  intervention_rate: number | null;
  difference: number | null;
  discordant: { baseline_only: number; intervention_only: number };
  mcnemar_exact_p: number;
}

export interface ExperimentAnalysis {
  schema_version: number;
  analysis_version: string;
  experiment_id: string | null;
  data_origin: DataOrigin;
  generated_at: string;
  seed: number;
  bootstrap_samples: number;
  confidence: number;
  available: boolean;
  reason: string | null;
  validation: {
    n_input: number;
    n_valid: number;
    n_invalid: number;
    invalid: Array<Record<string, unknown>>;
    n_complete_pairs: number;
    incomplete_pairs: Array<{ pair_id: string; methods: string[]; n_records: number }>;
  };
  methods: Record<string, MethodSummary>;
  paired: PairedSummary | null;
  success: SuccessSummary | null;
  randomization: { baseline_first: number; intervention_first: number };
  order_effect: {
    groups: Record<string, SummaryStats>;
    difference_mm: number | null;
    note: string;
  };
  failure_codes: Record<string, Record<string, number>>;
  warnings: string[];
  limitations: string[];
}

export interface ExperimentDetail {
  experiment: ExperimentRecord;
  trials: TrialRecord[];
  analysis: ExperimentAnalysis;
  duplicate?: boolean;
  storage_error?: Record<string, unknown> | null;
}

export interface ExperimentList {
  items: ExperimentSummary[];
  failure_codes: Record<string, string>;
  methods: Record<string, string>;
  schema_version: number;
}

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

export type StudioActor = { name: string; role: "manager" | "reviewer" | "collector" };

export interface AuthStatus {
  unified?: boolean;
  actor?: StudioActor | null;
  required: boolean;
  authenticated: boolean;
  session_ttl_s?: number;
}

export interface BuildInfo {
  product: string;
  product_version: string;
  api_version: string;
  schema_version: number;
  backend_package_version: string;
  studio_commit: string;
  source: string;
  expected_contract_hash: string;
}

/** Device-first console (device category) ---------------------------------- */

export type DeviceStatus =
  | "available"
  | "read_only"
  | "simulated"
  | "degraded"
  | "not_configured"
  | "not_connected"
  | "planned"
  | "blocked"
  | "offline";

export interface DeviceCapabilityDefinition {
  id: string;
  title: string;
  description: string;
}

export interface DeviceBinding {
  kind: string;
  status: DeviceStatus;
  detail: string;
  note: string;
}

export interface DeviceFunction {
  id: string;
  title: string;
  route: string;
  capability: string;
  capability_title: string;
  access: "read" | "intent" | "offline" | "static";
  implementation: "available" | "planned";
  description: string;
  feature_id: string | null;
  phase: string | null;
  requires_gateway: boolean;
  status: DeviceStatus;
  detail: string;
}

export interface DeviceCapabilityDetail {
  id: string;
  title: string;
  description: string;
  status: DeviceStatus;
}

export interface DeviceFact {
  label: string;
  value: string;
}

export interface DeviceAccessory {
  id: string;
  display_name: string;
  note: string;
  profile_ref: string;
  profile_sha256: string | null;
}

export interface DeviceJointLimit {
  name: string;
  min_deg: number;
  max_deg: number;
  max_velocity_deg_s: number | null;
  verified: boolean;
  note: string;
}

export interface DevicePose {
  id: string;
  label: string;
  joints_deg: Record<string, number>;
  source: string;
  verified: boolean;
  note: string;
}

export interface DeviceEntry {
  id: string;
  display_name: string;
  vendor: string;
  model: string;
  category: string;
  platform_status: "frozen" | "experimental" | "planned";
  data_status: "measured" | "partial" | "unknown";
  summary: string;
  profile_ref: string;
  profile_sha256: string | null;
  profile_version: string | null;
  active: boolean;
  binding: DeviceBinding;
  capabilities: string[];
  capability_status: { status: DeviceStatus; detail: string };
  capability_details: DeviceCapabilityDetail[];
  facts: DeviceFact[];
  contexts: DeviceFact[];
  sources: string[];
  joints: DeviceJointLimit[];
  poses: DevicePose[];
  accessories: DeviceAccessory[];
  functions: DeviceFunction[];
  function_summary: Partial<Record<DeviceStatus, number>>;
}

export interface DeviceCatalogPayload {
  schema_version: number;
  generated_at: string;
  active_device_id: string;
  catalog_version: string;
  catalog_hash: string;
  source: string;
  capabilities: Record<string, DeviceCapabilityDefinition>;
  devices: DeviceEntry[];
  summary: Partial<Record<DeviceStatus, number>>;
}

export interface DeviceDetailPayload extends DeviceCatalogPayload {
  device: DeviceEntry;
}

export interface ConsoleEntry {
  device_id: string;
  mode: "mock" | "hardware";
  capture: boolean;
  gateway_v1: boolean;
  piper_replay: boolean;
  legacy_gateway: boolean;
  note: string;
  active: boolean;
}

export interface ConsoleCatalogPayload {
  schema_version: number;
  default_device: string;
  active_device_id: string;
  context: string;
  config_hash: string;
  consoles: ConsoleEntry[];
}

export interface ActiveDeviceResult {
  active_device_id: string;
  previous_device_id: string;
  context: string;
  console: ConsoleEntry;
}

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
