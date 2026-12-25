export type Interval = { low: number; high: number; level: number; method: string };

export type ExperimentSummary = {
  id: number;
  name: string;
  status: string;
  primary_metric?: string;
  planned_sample_size?: number;
  latest_run_id?: number | null;
};

export type Finding = {
  check: string;
  severity: "info" | "warning" | "critical";
  message: string;
  blocks_decision: boolean;
  details: Record<string, unknown>;
};

export type QualityReport = {
  n_rows: number;
  n_users: number;
  findings: Finding[];
  blocks_decision: boolean;
  blocking_checks: string[];
  passed: boolean;
};

export type TestResult = {
  method: string;
  estimand: string;
  estimate: number;
  statistic: number | null;
  p_value: number | null;
  ci: Interval | null;
  n_control: number;
  n_treatment: number;
  extras: Record<string, unknown> & { relative_lift?: number | null };
  warnings: string[];
};

export type Guardrail = {
  metric: string;
  margin: number;
  higher_is_better: boolean;
  estimate?: number;
  ci?: { low: number; high: number; level: number };
  p_value?: number;
  non_inferior: boolean;
  harm: boolean;
  error?: string;
};

export type ImpactScenario = {
  absolute_lift_per_user: number;
  incremental_units: number;
  incremental_revenue: number | null;
};

export type Impact = {
  higher_is_better?: boolean;
  metric_type: string;
  unit: string;
  horizon_months: number;
  base: ImpactScenario;
  worst: ImpactScenario;
  best: ImpactScenario;
  uncertainty_note: string;
};

export type Decision = {
  label: string;
  reason_codes: string[];
  explanation: string;
  evidence?: { policy?: { minimum_practical_effect?: number | null } };
  /** A/B/n only: the arm the recommendation refers to, and each arm's own decision. */
  arm?: string;
  per_arm?: Record<string, { label: string; reason_codes: string[] }>;
};

export type ArmResult = {
  arm: string;
  estimate: number;
  improvement: number;
  ci: Interval | null;
  p_value: number | null;
  p_value_holm: number;
  rejected_holm: boolean;
  n_treatment: number;
  probability_of_superiority: number | null;
  guardrails_ok: boolean;
  decision: string;
  reason_codes: string[];
};

export type Methodology = Record<string, unknown> & {
  primary_metric?: string;
  metric_type?: string;
  higher_is_better?: boolean;
  treatment_arms?: string[];
  multiplicity?: string;
  detailed_arm?: string;
};

export type BayesianSummary = {
  model: string;
  probability_of_superiority?: number;
  expected_loss_ship?: number;
  credible_interval_lift?: [number, number];
  interpretation_note?: string;
  posterior_grid?: { x: number[]; control: number[]; treatment: number[] };
  overall?: BayesianSummary;
};

export type SegmentResult = {
  segment: string;
  estimate: number;
  ci: Interval | null;
  claim_type: string;
  p_value?: number | null;
  holm?: { p_adjusted: number };
  bh?: { p_adjusted: number };
};

export type AnalysisResult = {
  run_id: number;
  experiment_id: number;
  quality: QualityReport;
  decision: Decision;
  impact: Impact | null;
  analysis: {
    methodology: Methodology;
    frequentist: TestResult | null;
    bayesian: BayesianSummary | null;
    cuped: (Record<string, unknown> & { error?: string; raw?: TestResult; adjusted?: TestResult }) | null;
    segments: Record<string, { results: SegmentResult[] }>;
    causal: (Record<string, unknown> & { qini_curve?: Array<{ fraction: number; qini: number | null }> }) | null;
    guardrails: Guardrail[];
    warnings: string[];
    descriptives: Record<string, number | null> | null;
    arms?: ArmResult[];
    /** Set only with the O'Brien-Fleming stopping rule. */
    sequential?: SequentialResult | null;
  };
};

export type SequentialLook = {
  n_control: number;
  n_treatment: number;
  conversions_control: number;
  conversions_treatment: number;
};

export type SequentialResult = {
  decision: string;
  higher_is_better?: boolean;
  stopping_reason: string;
  interim_looks: Array<{ look: number; information_fraction: number; z: number | null; z_boundary: number; status: string }>;
};

export type Job<T> = { id: string; status: "queued" | "running" | "completed" | "failed"; result: T | null; error: string | null };

export type Settings = { version: string; random_seed: number; database: string; max_upload_mb: number };

export type SampleSizeResult = {
  n_total: number;
  n_control: number;
  n_treatment: number;
  alpha_per_comparison: number;
  duration?: { planned_days: number };
  higher_is_better?: boolean;
  power_curve: Array<{ mde_absolute: number; improvement?: number; power: number }>;
};
