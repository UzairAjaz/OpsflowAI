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
