export interface IncidentMeta {
  incident_id: string;
  window_start_ts: string;
  window_end_ts: string;
}

export interface Alert {
  service: string;
  rule: string;
  threshold: number;
  observed_error_rate: number;
  fired_at: string;
}

export interface MetricRow {
  ts: string;
  service: string;
  latency_p50_ms: number;
  latency_p99_ms: number;
  error_rate: number;
  rps: number;
}

export interface LogLine {
  ts: string;
  service: string;
  level: "INFO" | "WARN" | "ERROR";
  trace_id: string;
  request_id: string;
  upstream: string | null;
  status_code: number;
  latency_ms: number;
  message: string;
}

export interface ChangeEvent {
  service: string;
  text: string;
  ts: string;
  deploy_id?: string;
  change_id?: string;
  sha?: string;
}

export interface Changes {
  deploys: ChangeEvent[];
  config_changes: ChangeEvent[];
  commits: ChangeEvent[];
}

export interface ServiceSpec {
  calls: string[];
  p50_ms: number;
  p99_ms: number;
  error_rate: number;
  rps: number;
  timeout_ms: number;
  retry: { max_retries: number; backoff_ms: number };
}

export interface Topology {
  services: Record<string, ServiceSpec>;
}

export interface GroundTruth {
  incident_id: string;
  title: string;
  difficulty: string;
  root_service: string | null;
  fault_artifact: string;
  abstain_expected: boolean;
  blast_radius: string[];
  t0_ts: string;
  notes?: string;
}

export interface Evidence {
  type: "log" | "metric" | "trace" | "deploy" | "config_change" | "commit";
  service?: string;
  ts?: string;
  request_id?: string;
  message?: string;
  text?: string;
}

export interface Hypothesis {
  id: string;
  service: string;
  claim: string;
  falsification_query?: { tool: string; arguments: Record<string, unknown> };
  expected_if_true?: string;
  verdict?: "survive" | "killed" | "insufficient_evidence";
  evidence?: Evidence[];
  explanation?: string;
}

export interface Decision {
  incident_id: string;
  predicted_service: string | null;
  abstained: boolean;
  fault_artifact: string;
  surviving_hypothesis: Hypothesis | null;
  ruled_out: Hypothesis[];
  blast_radius: string[];
  remediation_proposal: string | null;
  postmortem_md: string;
}

export interface DiagnoseEvent {
  stage: "triage" | "hypothesis" | "falsifier" | "decision";
  status: "started" | "done";
  hypothesis_id?: string;
  result?: unknown;
}

export interface Approval {
  incident_id: string;
  reviewer: string;
  remediation_proposal: string;
  approved_at: string;
}
