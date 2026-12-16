// Domain response types for the Studio API; re-exported by ../types.ts.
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
