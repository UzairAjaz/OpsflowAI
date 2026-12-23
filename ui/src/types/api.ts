export type DashboardSummary = {
  open: number;
  resolved: number;
  resurfaced: number;
  awaiting_approval: number;
  awaiting_review: number;
  resolved_last_7d: number;
  resurfaced_last_7d: number;
  dlq_depth: number | null;
};

export type TrendPoint = {
  date: string;
  open: number;
  resolved: number;
  resurfaced: number;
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

export type RoutingFallback =
  | "project_branch"
  | "manual_review"
  | "analysis_only";

export type ProjectRoute = {
  route_id: string;
  source_log_group: string;
  target_branch: string;
  environment: string | null;
  enabled: boolean;
  created_at: string;
  updated_at: string;
};

export type ProjectRouteInput = {
  source_log_group: string;
  target_branch: string;
  environment?: string | null;
};

export type Project = {
  mapping_id: string;
  tenant_id: string;
  service: string;
  repo_full_name: string;
  repo_url: string;
  repo_path: string;
  target_branch: string;
  routing_fallback: RoutingFallback;
  routes: ProjectRoute[];
  github_installation_id?: number | null;
  ingestion_mode?: string;
  ingestion_status?: string;
  ingestion_last_error?: string | null;
  last_ingested_at?: string | null;
  test_command: string | null;
  local_repo_root: string | null;
  language: string;
  log_group: string | null;
  enabled: boolean;
  code_fix_enabled: boolean;
  effective_code_fix_enabled: boolean;
  health_scan_enabled?: boolean;
  health_auto_fix_enabled?: boolean;
  health_excluded_paths?: string | null;
  health_severity_threshold?: string;
  health_scan_interval_minutes?: number;
  last_health_scan_at?: string | null;
  created_at: string;
  updated_at: string;
};

export type ProjectCreate = {
  tenant_id?: string;
  service: string;
  repo_url: string;
  repo_path?: string;
  target_branch: string;
  routing_fallback: RoutingFallback;
  routes: ProjectRouteInput[];
  github_installation_id?: number | null;
  ingestion_mode?: "cloudwatch_poll" | "legacy_sqs";
  test_command?: string | null;
  local_repo_root?: string | null;
  language?: string;
  log_group?: string | null;
  enabled: boolean;
  code_fix_enabled: boolean;
  health_scan_enabled?: boolean;
  health_auto_fix_enabled?: boolean;
  health_excluded_paths?: string | null;
  health_severity_threshold?: "low" | "medium" | "high" | "critical";
  health_scan_interval_minutes?: number;
};

export type ProjectUpdate = {
  repo_url?: string;
  repo_path?: string;
  target_branch?: string;
  routing_fallback?: RoutingFallback;
  routes?: ProjectRouteInput[];
  github_installation_id?: number | null;
  ingestion_mode?: "cloudwatch_poll" | "legacy_sqs";
  test_command?: string | null;
  local_repo_root?: string | null;
  language?: string;
  log_group?: string | null;
  enabled?: boolean;
  code_fix_enabled?: boolean;
  health_scan_enabled?: boolean;
  health_auto_fix_enabled?: boolean;
  health_excluded_paths?: string | null;
  health_severity_threshold?: "low" | "medium" | "high" | "critical";
  health_scan_interval_minutes?: number;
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

export type MembershipSummary = {
  tenant_id: string;
  name: string;
  slug: string;
  role: string;
  status: string;
  logo_url?: string | null;
};

export type Principal = {
  user_id?: string | null;
  tenant_id: string;
  subject: string;
  role: string;
  email?: string | null;
  display_name?: string | null;
  avatar_url?: string | null;
  is_platform_admin?: boolean;
  memberships?: MembershipSummary[];
};

export type UserProfile = {
  user_id: string;
  tenant_id: string;
  email: string;
  display_name: string | null;
  avatar_url: string | null;
  avatar_source: "url" | "upload" | "initials";
  pending_email: string | null;
  pending_email_requested_at: string | null;
  role: TeamRole;
  is_platform_admin: boolean;
  memberships: MembershipSummary[];
  created_at: string | null;
};

export type EmailChangeResponse = {
  status: string;
  detail: string;
  pending_email: string;
  action_url: string | null;
};

export type UserProfileUpdate = {
  display_name?: string;
  avatar_url?: string | null;
};

export type AuthResponse = {
  access_token: string;
  token_type: string;
  expires_in: number;
  principal: Principal;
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
  target_branch: string | null;
  routing_fallback: string | null;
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
  resolved_target_branch: string | null;
  route_id: string | null;
  routing_source: string | null;
  routing_route: ProjectRoute | null;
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
  source?: string;
  reason?: string;
  graph_status?: string | null;
};

export type AwsCredentialType = "role_arn" | "access_key";

export type AwsCredentialInput = {
  auth_type: AwsCredentialType;
  region: string;
  role_arn?: string | null;
  external_id?: string | null;
  access_key_id?: string | null;
  secret_access_key?: string | null;
  log_groups: string[];
};

export type TeamRole = "owner" | "admin" | "approver" | "responder" | "viewer";

export type TeamMember = {
  user_id: string;
  email: string;
  display_name: string | null;
  role: TeamRole;
  status: string;
  last_login_at: string | null;
  joined_at: string;
};

export type TeamInvitation = {
  invitation_id: string;
  email: string;
  role: TeamRole;
  expires_at: string;
  created_at: string;
  invite_url: string | null;
  email_sent: boolean;
  email_detail: string;
};

export type AuditEvent = {
  log_id: string;
  tenant_id: string;
  incident_id: string | null;
  project_id: string | null;
  project_name: string | null;
  action: string;
  actor: string;
  actor_user_id: string | null;
  ip: string | null;
  user_agent: string | null;
  details: Record<string, unknown>;
  created_at: string;
};

export type WorkspaceSummary = {
  tenant_id: string;
  name: string;
  slug: string;
  role: TeamRole;
  status: string;
  description?: string | null;
};

export type WorkspaceCreateInput = {
  name: string;
  description?: string;
};

export type WorkspaceExport = {
  exported_at: string;
  workspace: {
    tenant_id: string;
    name: string;
    slug: string;
    plan: string;
    status: string;
    created_at: string | null;
  };
  members: TeamMember[];
  projects: Array<Record<string, unknown>>;
  incidents: Array<Record<string, unknown>>;
  audit: Array<Record<string, unknown>>;
};

export type SampleIncidentResponse = {
  incident_id: string;
  thread_id: string;
  service: string;
  status: string;
  analysis_only: boolean;
  message: string;
};

export type AwsSetupInfo = {
  opsflow_account_id: string | null;
  role_auth_preferred: boolean;
  validation_timeout_seconds: number;
};

export type AwsValidationResult = {
  account_id: string;
  arn: string;
  region: string;
  auth_type: AwsCredentialType;
  log_groups: string[];
  validated_at: string;
};

export type AwsCredentialSummary = {
  provider: string;
  credential_type: string;
  region: string;
  account_id: string | null;
  arn: string | null;
  log_groups: string[];
  status: string;
  last4: string | null;
  last_validated_at: string | null;
  updated_at: string | null;
};

export type HealthAgent = {
  name: string;
  description: string;
  version: string;
  supports_llm: boolean;
  categories: string[];
};

export type HealthScan = {
  scan_id: string;
  tenant_id: string;
  mapping_id: string;
  trigger: string;
  status: string;
  requested_by: string | null;
  requested_agents: string[];
  use_llm: boolean;
  base_branch: string;
  base_commit_sha: string | null;
  scanner_version: string | null;
  model_name: string | null;
  stats: Record<string, unknown>;
  error: string | null;
  started_at: string | null;
  finished_at: string | null;
  created_at: string;
};

export type HealthFinding = {
  finding_id: string;
  tenant_id: string;
  mapping_id: string;
  last_scan_id: string | null;
  fingerprint: string;
  agent: string;
  rule_id: string;
  category: string;
  severity: "low" | "medium" | "high" | "critical";
  confidence: number;
  status: "open" | "pr_opened" | "ignored" | "resolved";
  source: string;
  auto_fixable: boolean;
  file_path: string;
  line_start: number | null;
  line_end: number | null;
  title: string;
  explanation: string;
  evidence: Record<string, unknown>;
  suggested_fix: string | null;
  branch_name: string | null;
  pr_number: number | null;
  pr_url: string | null;
  pr_state: string | null;
  fix_commit_sha: string | null;
  ci_status: string | null;
  fix_status: string | null;
  fix_error: string | null;
  decision_reason: string | null;
  feedback: Record<string, unknown>;
  first_seen_at: string;
  last_seen_at: string;
  ignored_at: string | null;
  resolved_at: string | null;
  created_at: string;
  updated_at: string;
};

export type HealthFindingListResponse = {
  items: HealthFinding[];
  total: number;
};

export type HealthScanDetail = HealthScan & {
  findings: HealthFinding[];
};

export type HealthStatus = {
  environment_enabled: boolean;
  global_enabled: boolean;
  global_effective: boolean;
  platform_kill_switch_active: boolean;
  analysis_only: boolean;
  project_enabled: boolean | null;
  project_scan_enabled: boolean | null;
  project_auto_fix_enabled: boolean | null;
  enabled: boolean;
  llm_enabled: boolean;
};

export type ProjectHealthSummary = {
  mapping_id: string;
  tenant_id: string;
  service: string;
  repo_full_name: string;
  health_scan_enabled: boolean;
  health_auto_fix_enabled: boolean;
  effective_enabled: boolean;
  severity_threshold: string;
  last_health_scan_at: string | null;
  open_findings: number;
  critical_findings: number;
  high_findings: number;
  draft_prs: number;
  last_scan_status: string | null;
  last_scan_at: string | null;
};

export type HealthSummary = {
  enabled: boolean;
  llm_enabled: boolean;
  total_projects: number;
  projects_with_findings: number;
  open_findings: number;
  auto_fixable_findings: number;
  draft_prs_open: number;
  findings_by_severity: Record<string, number>;
  findings_by_status: Record<string, number>;
  findings_by_category: Record<string, number>;
  findings_by_agent: Record<string, number>;
  last_scan_at: string | null;
  projects: ProjectHealthSummary[];
};

export type HealthFixResponse = {
  status: string;
  finding_id: string;
  pr_number?: number | null;
  pr_url?: string | null;
  branch?: string | null;
  commit_sha?: string | null;
  ci?: Record<string, unknown> | null;
  error?: string | null;
  reason?: string | null;
  errors?: string[] | null;
};

export type HealthFindingFeedbackDecision =
  | "accepted"
  | "rejected"
  | "false_positive";

export type MemoryStatus = {
  environment_enabled: boolean;
  global_enabled: boolean;
  global_effective: boolean;
  tenant_enabled: boolean | null;
  enabled: boolean;
  shadow_mode: boolean;
  embedding_backend: string;
  embedding_model: string;
  queue_name: string;
  max_results: number;
  max_context_chars: number;
  postmortem_use_llm: boolean;
};

export type MemoryEntry = {
  memory_id: string;
  tenant_id: string;
  mapping_id: string | null;
  service: string | null;
  source_type: string;
  source_id: string;
  title: string;
  content: string;
  metadata: Record<string, unknown>;
  outcome_score: number;
  status: string;
  similarity: number | null;
  score: number | null;
  created_at: string;
  updated_at: string;
};

export type MemorySearchResponse = {
  items: MemoryEntry[];
  total: number;
};

export type MemoryRetrieval = {
  retrieval_id: string;
  tenant_id: string;
  mapping_id: string | null;
  service: string | null;
  target_type: string;
  target_id: string;
  query: string;
  memory_ids: string[];
  used_in_prompt: boolean;
  shadow_mode: boolean;
  created_at: string;
  memories: MemoryEntry[];
};

export type Postmortem = {
  thread_id: string;
  memory_id: string;
  title: string;
  content: string;
  metadata: Record<string, unknown>;
  generated_at: string;
  updated_at: string;
};
