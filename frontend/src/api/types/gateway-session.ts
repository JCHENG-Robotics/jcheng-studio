// Domain response types for the Studio API; re-exported by ../types.ts.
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
