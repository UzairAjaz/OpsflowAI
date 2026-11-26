export type DashboardSummary = {
  open: number;
  resolved: number;
  regressed: number;
  awaiting_approval: number;
  awaiting_review: number;
  resolved_last_7d: number;
  regressed_last_7d: number;
  dlq_depth: number | null;
};

export type TrendPoint = {
  date: string;
  open: number;
  resolved: number;
  regressed: number;
  total: number;
};

export type IntegrationHealth = {
  name: string;
  status: "ok" | "degraded" | "down" | "unknown";
  latency_ms: number | null;
  detail: string;
};

export type HealthResponse = {
  checked_at: string;
  integrations: IntegrationHealth[];
};

export type Project = {
  mapping_id: string;
  tenant_id: string;
  service: string;
  repo_full_name: string;
  repo_url: string;
  repo_path: string;
  base_branch: string;
  test_command: string | null;
  local_repo_root: string | null;
  language: string;
  log_group: string | null;
  enabled: boolean;
  code_fix_enabled: boolean;
  effective_code_fix_enabled: boolean;
  created_at: string;
  updated_at: string;
};

export type ProjectCreate = {
  tenant_id: string;
  service: string;
  repo_url: string;
  repo_path?: string;
  base_branch: string;
  test_command?: string | null;
  local_repo_root?: string | null;
  language?: string;
  log_group?: string | null;
  enabled: boolean;
  code_fix_enabled: boolean;
};

export type ProjectUpdate = {
  repo_url?: string;
  repo_path?: string;
  base_branch?: string;
  test_command?: string | null;
  local_repo_root?: string | null;
  language?: string;
  log_group?: string | null;
  enabled?: boolean;
  code_fix_enabled?: boolean;
};

export type ProjectKillSwitch = {
  mapping_id: string;
  tenant_id: string;
  service: string;
  enabled: boolean;
  code_fix_enabled: boolean;
  effective_enabled: boolean;
};

export type KillSwitchState = {
  environment_enabled: boolean;
  global_enabled: boolean;
  global_effective: boolean;
  analysis_only: boolean;
  projects: ProjectKillSwitch[];
};

export type Principal = {
  tenant_id: string;
  subject: string;
  role: string;
};

export type TimelineEvent = {
  type: string;
  label: string;
  timestamp: string;
  actor: string;
  details: Record<string, unknown>;
};

export type ProjectSummary = {
  mapping_id: string | null;
  tenant_id: string;
  service: string;
  repo_full_name: string | null;
  repo_url: string | null;
  base_branch: string | null;
  test_command: string | null;
  local_repo_root: string | null;
  log_group: string | null;
  enabled: boolean;
  code_fix_enabled: boolean;
};

export type IncidentSummary = {
  incident_id: string;
  thread_id: string;
  tenant_id: string;
  service: string;
  environment: string | null;
  error_class: string | null;
  error_message: string | null;
  severity: string;
  status: string;
  stage: string;
  approval_type: "remediation" | "draft_pr" | null;
  occurrences: number;
  first_seen: string | null;
  last_seen: string | null;
  created_at: string;
  file_path: string | null;
  line_number: number | null;
  commit_sha: string | null;
  fix_status: string | null;
  ci_status: string | null;
  pr_number: number | null;
  pr_url: string | null;
  pr_state: string | null;
  verification_status: string | null;
  analysis_only: boolean;
};

export type IncidentListResponse = {
  items: IncidentSummary[];
  next_cursor: string | null;
  total: number;
};

export type ValidationResult = {
  static?: {
    ok: boolean;
    errors: string[];
    added_lines: number;
    removed_lines: number;
  };
  tests?: {
    status: string;
    command: string;
    exit_code: number | null;
    duration_ms: number;
    output: string;
    error: string;
  };
};

export type IncidentDetail = IncidentSummary & {
  source: string;
  log_group: string | null;
  log_stream: string | null;
  error_fingerprint: string | null;
  trace_id: string | null;
  request_id: string | null;
  stack_trace: string | null;
  fix_error: string | null;
  branch_name: string | null;
  patch_diff: string | null;
  validation_result: ValidationResult | null;
  model_name: string | null;
  fix_commit_sha: string | null;
  merged_at: string | null;
  merge_commit_sha: string | null;
  verification_started_at: string | null;
  verification_deadline: string | null;
  revert_pr_number: number | null;
  revert_pr_url: string | null;
  revert_status: string | null;
  resolved_at: string | null;
  project: ProjectSummary | null;
  timeline: TimelineEvent[];
};

export type ApprovalQueueItem = {
  thread_id: string;
  approval_type: "remediation" | "draft_pr";
  tenant_id: string;
  service: string;
  error_class: string | null;
  error_message: string | null;
  severity: string;
  status: string;
  created_at: string;
  approval_requested_at: string | null;
  pr_number: number | null;
  pr_url: string | null;
  ci_status: string | null;
  fix_status: string | null;
  occurrences: number;
};

export type ApprovalQueueResponse = {
  items: ApprovalQueueItem[];
  total: number;
};

export type IncidentActionResponse = {
  status: string;
  thread_id: string;
  detail: Record<string, unknown>;
};

export type ApprovalDecisionResponse = {
  status: string;
  thread_id: string;
  approved?: boolean;
  approver?: string;
  graph_status?: string | null;
};
