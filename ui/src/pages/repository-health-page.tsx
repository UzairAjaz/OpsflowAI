import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  ExternalLink,
  EyeOff,
  FileWarning,
  GitPullRequest,
  Loader2,
  Play,
  RefreshCw,
  RotateCcw,
  Search,
  ShieldAlert,
  Sparkles,
  ThumbsDown,
  ThumbsUp,
} from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";

import { PageHeader } from "@/components/page-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import { useDebouncedValue } from "@/hooks/use-debounced-value";
import { useSimilarFindingMemories } from "@/hooks/use-memory";
import { usePrincipal } from "@/hooks/use-principal";
import { useProjects } from "@/hooks/use-projects";
import {
  useCreateHealthDraftPr,
  useFeedbackHealthFinding,
  useHealthFindings,
  useHealthScans,
  useHealthStatus,
  useHealthSummary,
  useIgnoreHealthFinding,
  useReopenHealthFinding,
  useTriggerHealthScan,
} from "@/hooks/use-repository-health";
import { formatDateTime, formatRelative } from "@/lib/format";
import { canManageWorkspace, normalizeRole } from "@/lib/permissions";
import { errorMessage, notifyError, notifySuccess } from "@/lib/toast";
import { cn } from "@/lib/utils";
import type { HealthFinding, HealthScan } from "@/types/api";

const severityOptions = ["all", "critical", "high", "medium", "low"] as const;
const statusOptions = ["all", "open", "pr_opened", "ignored", "resolved"] as const;
const categoryOptions = [
  "all",
  "secret",
  "security",
  "bug_risk",
  "unused_code",
  "tech_debt",
  "dependency",
  "testing",
] as const;

function severityVariant(severity: string) {
  if (severity === "critical") return "danger" as const;
  if (severity === "high") return "warning" as const;
  if (severity === "medium") return "info" as const;
  return "outline" as const;
}

function statusVariant(status: string) {
  if (status === "open") return "warning" as const;
  if (status === "pr_opened") return "ai" as const;
  if (status === "resolved") return "success" as const;
  return "outline" as const;
}

function scanStatusVariant(status: string) {
  if (status === "completed") return "success" as const;
  if (status === "failed") return "danger" as const;
  if (status === "running") return "ai" as const;
  return "outline" as const;
}

function asNumber(value: unknown): number {
  return typeof value === "number" && Number.isFinite(value) ? value : 0;
}

function evidenceExcerpt(finding: HealthFinding): string {
  const excerpt = finding.evidence?.excerpt;
  if (typeof excerpt === "string" && excerpt.trim()) return excerpt;
  return finding.explanation;
}

function StatCard({
  label,
  value,
  icon: Icon,
  tone = "neutral",
}: {
  label: string;
  value: number | string;
  icon: typeof Activity;
  tone?: "neutral" | "warning" | "danger" | "ai" | "positive";
}) {
  return (
    <div className="flex items-center gap-3 rounded-xl border border-border/60 bg-surface/30 px-3 py-2.5">
      <span
        className={cn(
          "flex h-8 w-8 items-center justify-center rounded-lg border",
          tone === "neutral" && "border-border/60 bg-card text-muted-foreground",
          tone === "warning" && "border-warning/20 bg-warning/10 text-warning",
          tone === "danger" && "border-critical/20 bg-critical/10 text-critical",
          tone === "positive" && "border-success/20 bg-success/10 text-success",
          tone === "ai" && "border-ai/20 bg-ai/10 text-ai",
        )}
      >
        <Icon className="h-3.5 w-3.5" />
      </span>
      <div className="min-w-0">
        <p className="mono-label">{label}</p>
        <p className="mt-0.5 font-mono text-lg font-semibold tabular-nums">
          {value}
        </p>
      </div>
    </div>
  );
}

function ScanRow({ scan }: { scan: HealthScan }) {
  const stats = scan.stats ?? {};
  const total = asNumber(stats.findings_total);
  const newCount = asNumber(stats.findings_new);
  const resolved = asNumber(stats.findings_resolved);
  const duration = asNumber(stats.duration_ms);
  return (
    <div className="grid gap-2 border-b border-border/50 px-4 py-3 text-[12px] last:border-b-0 md:grid-cols-[150px_90px_90px_1fr_120px] md:items-center">
      <div>
        <p className="font-medium text-foreground">{formatDateTime(scan.created_at)}</p>
        <p className="text-[10px] text-muted-foreground">
          {formatRelative(scan.created_at)}
        </p>
      </div>
      <div>
        <Badge variant={scanStatusVariant(scan.status)}>{scan.status}</Badge>
      </div>
      <div className="text-muted-foreground">{scan.trigger}</div>
      <div className="min-w-0">
        <p className="truncate font-mono text-[11px] text-foreground">
          {scan.base_branch}
          {scan.base_commit_sha ? ` @ ${scan.base_commit_sha.slice(0, 8)}` : ""}
        </p>
        <p className="mt-0.5 text-[10px] text-muted-foreground">
          {total} findings · {newCount} new · {resolved} resolved
          {scan.error ? ` · ${scan.error.slice(0, 80)}` : ""}
        </p>
      </div>
      <div className="text-right font-mono text-[10px] text-muted-foreground">
        {duration ? `${(duration / 1000).toFixed(1)}s` : scan.status === "queued" ? "queued" : "—"}
      </div>
    </div>
  );
}

export function RepositoryHealthPage() {
  const principal = usePrincipal();
  const projects = useProjects();
  const queryClient = useQueryClient();
  const role = normalizeRole(principal.data?.role);
  const canTrigger = role === "owner" || role === "admin" || role === "responder";
  const canAdmin = canManageWorkspace(principal.data?.role);

  const [selectedProject, setSelectedProject] = useState("");
  const [severity, setSeverity] = useState<string>("all");
  const [status, setStatus] = useState<string>("all");
  const [category, setCategory] = useState<string>("all");
  const [search, setSearch] = useState("");
  const [useLlm, setUseLlm] = useState(false);
  const [selectedFindingId, setSelectedFindingId] = useState<string | null>(null);
  const debouncedSearch = useDebouncedValue(search, 300);

  const projectList = projects.data ?? [];
  const effectiveProject =
    selectedProject || projectList[0]?.mapping_id || "all";
  const mappingId = effectiveProject === "all" ? undefined : effectiveProject;
  const projectById = useMemo(
    () => new Map(projectList.map((item) => [item.mapping_id, item])),
    [projectList],
  );

  const healthStatus = useHealthStatus(mappingId);
  const summary = useHealthSummary(mappingId);
  const scans = useHealthScans(mappingId);
  const findings = useHealthFindings({
    mappingId,
    status,
    severity,
    category,
    search: debouncedSearch,
    limit: 200,
  });
  const triggerScan = useTriggerHealthScan();
  const ignoreFinding = useIgnoreHealthFinding();
  const reopenFinding = useReopenHealthFinding();
  const feedbackFinding = useFeedbackHealthFinding();
  const createDraftPr = useCreateHealthDraftPr();
  const similarFindingMemories = useSimilarFindingMemories(selectedFindingId);

  const items = findings.data?.items ?? [];
  const selectedFinding =
    items.find((item) => item.finding_id === selectedFindingId) ?? null;
  const relatedHistory = similarFindingMemories.data?.items ?? [];
  const activeScans = (scans.data ?? []).some(
    (scan) => scan.status === "queued" || scan.status === "running",
  );
  const previousActive = useRef(false);
  useEffect(() => {
    if (previousActive.current && !activeScans) {
      queryClient.invalidateQueries({ queryKey: ["repository-health"] });
      queryClient.invalidateQueries({ queryKey: ["projects"] });
    }
    previousActive.current = activeScans;
  }, [activeScans, queryClient]);

  const stats = summary.data;
  const openFindings = stats?.open_findings ?? 0;
  const criticalHigh =
    (stats?.findings_by_severity.critical ?? 0) +
    (stats?.findings_by_severity.high ?? 0);
  const draftPrs = stats?.draft_prs_open ?? 0;
  const autoFixable = stats?.auto_fixable_findings ?? 0;

  const scanDisabled =
    !canTrigger ||
    effectiveProject === "all" ||
    triggerScan.isPending ||
    healthStatus.data?.enabled === false;

  async function handleRunScan() {
    if (effectiveProject === "all") {
      notifyError("Select a project before running a scan.");
      return;
    }
    try {
      const scan = await triggerScan.mutateAsync({
        mapping_id: effectiveProject,
        use_llm: useLlm,
      });
      notifySuccess(
        scan.status === "queued"
          ? "Repository health scan queued."
          : `Scan ${scan.status}.`,
      );
    } catch (error) {
      notifyError(errorMessage(error));
    }
  }

  async function handleIgnore(finding: HealthFinding) {
    try {
      await ignoreFinding.mutateAsync({ findingId: finding.finding_id });
      notifySuccess("Finding ignored.");
    } catch (error) {
      notifyError(errorMessage(error));
    }
  }

  async function handleReopen(finding: HealthFinding) {
    try {
      await reopenFinding.mutateAsync(finding.finding_id);
      notifySuccess("Finding reopened.");
    } catch (error) {
      notifyError(errorMessage(error));
    }
  }

  async function handleDraftPr(finding: HealthFinding) {
    try {
      const result = await createDraftPr.mutateAsync(finding.finding_id);
      if (result.pr_url) {
        notifySuccess(`Draft PR ready: ${result.pr_url}`);
      } else if (result.status === "fix_failed" || result.status === "tests_failed") {
        notifyError(result.error || `Draft PR failed (${result.status}).`);
      } else {
        notifySuccess(`Draft PR status: ${result.status}`);
      }
    } catch (error) {
      notifyError(errorMessage(error));
    }
  }

  async function handleFeedback(
    finding: HealthFinding,
    decision: "accepted" | "rejected" | "false_positive",
  ) {
    try {
      await feedbackFinding.mutateAsync({ findingId: finding.finding_id, decision });
      notifySuccess(`Recorded feedback: ${decision.replace("_", " ")}.`);
    } catch (error) {
      notifyError(errorMessage(error));
    }
  }

  function refreshAll() {
    healthStatus.refetch();
    summary.refetch();
    scans.refetch();
    findings.refetch();
  }

  const scanningNow = activeScans || triggerScan.isPending;

  return (
    <div className="space-y-5">
      <PageHeader
        eyebrow="Proactive repository agents"
        title="Repository health"
        description="Scan connected repositories for secrets, bugs, security risks, dependency drift, and test gaps before they reach production. AI findings are advisory; Draft PRs require human review."
        actions={
          <>
            <Button
              variant="outline"
              size="sm"
              onClick={refreshAll}
              disabled={healthStatus.isFetching || summary.isFetching}
            >
              <RefreshCw
                className={cn(
                  "h-3.5 w-3.5",
                  (healthStatus.isFetching || summary.isFetching) && "animate-spin",
                )}
              />
              Refresh
            </Button>
            <Button
              size="sm"
              onClick={() => void handleRunScan()}
              disabled={scanDisabled}
            >
              {triggerScan.isPending ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Play className="h-3.5 w-3.5" />
              )}
              Run scan
            </Button>
          </>
        }
      />

      {healthStatus.data && !healthStatus.data.enabled ? (
        <Card className="border-warning/30 bg-warning/5 p-4">
          <div className="flex items-start gap-2.5 text-[12px] leading-5">
            <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-warning" />
            <div>
              <p className="font-medium text-foreground">
                Repository health agent is paused or disabled
              </p>
              <p className="mt-0.5 text-muted-foreground">
                {healthStatus.data.platform_kill_switch_active
                  ? "The platform kill switch is active."
                  : "Enable HEALTH_AGENT_ENABLED, the workspace health switch, and the project health settings to run scans."}
              </p>
            </div>
          </div>
        </Card>
      ) : null}

      {healthStatus.data?.analysis_only ? (
        <Card className="border-info/30 bg-info/5 p-4">
          <div className="flex items-start gap-2.5 text-[12px] leading-5">
            <Sparkles className="mt-0.5 h-4 w-4 shrink-0 text-info" />
            <p className="text-muted-foreground">
              Analysis-only mode is enabled: scans still run and findings are
              stored, but new Draft PRs are blocked.
            </p>
          </div>
        </Card>
      ) : null}

      <Card className="p-4">
        <div className="grid gap-3 lg:grid-cols-[minmax(0,1.5fr)_auto] lg:items-end">
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <div className="space-y-1.5 sm:col-span-2">
              <Label htmlFor="health-project">Project</Label>
              <Select
                id="health-project"
                value={effectiveProject}
                onChange={(event) => setSelectedProject(event.target.value)}
              >
                <option value="all">All projects</option>
                {projectList.map((project) => (
                  <option key={project.mapping_id} value={project.mapping_id}>
                    {project.service} · {project.repo_full_name}
                  </option>
                ))}
              </Select>
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="health-severity">Severity</Label>
              <Select
                id="health-severity"
                value={severity}
                onChange={(event) => setSeverity(event.target.value)}
              >
                {severityOptions.map((value) => (
                  <option key={value} value={value}>
                    {value === "all" ? "All severities" : value}
                  </option>
                ))}
              </Select>
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="health-status">Status</Label>
              <Select
                id="health-status"
                value={status}
                onChange={(event) => setStatus(event.target.value)}
              >
                {statusOptions.map((value) => (
                  <option key={value} value={value}>
                    {value === "all" ? "All statuses" : value.replace("_", " ")}
                  </option>
                ))}
              </Select>
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="health-category">Category</Label>
              <Select
                id="health-category"
                value={category}
                onChange={(event) => setCategory(event.target.value)}
              >
                {categoryOptions.map((value) => (
                  <option key={value} value={value}>
                    {value === "all" ? "All categories" : value.replace("_", " ")}
                  </option>
                ))}
              </Select>
            </div>
            <div className="space-y-1.5 sm:col-span-2">
              <Label htmlFor="health-search">Search</Label>
              <div className="relative">
                <Search className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted-foreground" />
                <Input
                  id="health-search"
                  value={search}
                  onChange={(event) => setSearch(event.target.value)}
                  placeholder="Search findings, files, explanations"
                  className="pl-8"
                />
              </div>
            </div>
            <div className="flex items-center justify-between gap-3 rounded-lg border border-border/60 bg-surface/40 px-3 py-2 sm:col-span-2">
              <div className="min-w-0">
                <p className="text-[12px] font-medium text-foreground">
                  Include LLM review
                </p>
                <p className="text-[10px] text-muted-foreground">
                  {healthStatus.data?.llm_enabled
                    ? "Bounded Ollama review of selected files."
                    : "Disabled by HEALTH_LLM_ENABLED."}
                </p>
              </div>
              <Switch
                checked={useLlm && Boolean(healthStatus.data?.llm_enabled)}
                disabled={!healthStatus.data?.llm_enabled}
                onCheckedChange={setUseLlm}
              />
            </div>
          </div>
        </div>
        {scanningNow ? (
          <p className="mt-3 flex items-center gap-1.5 text-[11px] text-muted-foreground">
            <Loader2 className="h-3 w-3 animate-spin" />
            Scan in progress — results will refresh automatically.
          </p>
        ) : null}
      </Card>

      <div className="grid grid-cols-2 gap-2.5 lg:grid-cols-4">
        <StatCard label="Open findings" value={openFindings} icon={FileWarning} tone="ai" />
        <StatCard
          label="Critical + high"
          value={criticalHigh}
          icon={AlertTriangle}
          tone={criticalHigh > 0 ? "danger" : "neutral"}
        />
        <StatCard label="Draft PRs open" value={draftPrs} icon={GitPullRequest} tone="positive" />
        <StatCard label="Auto-fixable" value={autoFixable} icon={Sparkles} tone="warning" />
      </div>

      <Card className="overflow-hidden">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border/60 px-4 py-3">
          <div>
            <h2 className="text-sm font-semibold tracking-tight">Findings</h2>
            <p className="text-[11px] text-muted-foreground">
              {findings.data?.total ?? items.length} matching finding(s)
              {stats?.projects_with_findings
                ? ` across ${stats.projects_with_findings} project(s)`
                : ""}
            </p>
          </div>
          {findings.isFetching ? (
            <Loader2 className="h-3.5 w-3.5 animate-spin text-muted-foreground" />
          ) : null}
        </div>
        {findings.error ? (
          <div className="px-4 py-8 text-center text-[12px] text-critical">
            {errorMessage(findings.error)}
          </div>
        ) : null}
        {findings.isLoading ? (
          <div className="flex items-center justify-center gap-2 px-4 py-12 text-[12px] text-muted-foreground">
            <Loader2 className="h-4 w-4 animate-spin" />
            Loading findings…
          </div>
        ) : items.length === 0 ? (
          <div className="flex flex-col items-center px-4 py-12 text-center">
            <CheckCircle2 className="h-6 w-6 text-success" />
            <p className="mt-2 text-[13px] font-medium">No findings match these filters</p>
            <p className="mt-1 max-w-md text-[11px] leading-5 text-muted-foreground">
              Run a scan on a project to populate repository health findings, or
              relax the filters above.
            </p>
          </div>
        ) : (
          <div className="divide-y divide-border/50">
            {items.map((finding) => {
              const project = projectById.get(finding.mapping_id);
              return (
                <div
                  key={finding.finding_id}
                  className="flex flex-col gap-2 px-4 py-3 sm:flex-row sm:items-start sm:justify-between"
                >
                  <button
                    type="button"
                    onClick={() => setSelectedFindingId(finding.finding_id)}
                    className="min-w-0 flex-1 text-left"
                  >
                    <div className="flex flex-wrap items-center gap-1.5">
                      <Badge variant={severityVariant(finding.severity)}>
                        {finding.severity}
                      </Badge>
                      <Badge variant={statusVariant(finding.status)}>
                        {finding.status.replace("_", " ")}
                      </Badge>
                      <Badge variant="outline">{finding.category.replace("_", " ")}</Badge>
                      {finding.source === "llm" ? (
                        <Badge variant="ai">LLM</Badge>
                      ) : null}
                      {finding.auto_fixable ? (
                        <Badge variant="info">auto-fixable</Badge>
                      ) : null}
                    </div>
                    <p className="mt-1.5 text-[13px] font-medium leading-5 text-foreground">
                      {finding.title}
                    </p>
                    <p className="mt-0.5 line-clamp-2 text-[11px] leading-4 text-muted-foreground">
                      {finding.explanation}
                    </p>
                    <p className="mt-1.5 font-mono text-[10px] text-muted-foreground">
                      {project ? `${project.service} · ` : ""}
                      {finding.file_path}
                      {finding.line_start ? `:${finding.line_start}` : ""}
                    </p>
                  </button>
                  <div className="flex shrink-0 flex-wrap items-center gap-1.5">
                    {finding.pr_url ? (
                      <a
                        href={finding.pr_url}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex items-center gap-1 rounded-md border border-border/70 px-2 py-1 text-[11px] text-ai hover:bg-accent/50"
                      >
                        PR #{finding.pr_number}
                        <ExternalLink className="h-3 w-3" />
                      </a>
                    ) : null}
                    {canTrigger &&
                    finding.auto_fixable &&
                    finding.status === "open" ? (
                      canAdmin ? (
                        <Button
                          variant="outline"
                          size="xs"
                          onClick={() => void handleDraftPr(finding)}
                          disabled={createDraftPr.isPending}
                        >
                          <GitPullRequest className="h-3 w-3" />
                          Draft PR
                        </Button>
                      ) : null
                    ) : null}
                    {canTrigger &&
                    (finding.status === "open" || finding.status === "pr_opened") ? (
                      <Button
                        variant="ghost"
                        size="xs"
                        onClick={() => void handleIgnore(finding)}
                        disabled={ignoreFinding.isPending}
                      >
                        <EyeOff className="h-3 w-3" />
                        Ignore
                      </Button>
                    ) : null}
                    {canTrigger &&
                    (finding.status === "ignored" || finding.status === "resolved") ? (
                      <Button
                        variant="ghost"
                        size="xs"
                        onClick={() => void handleReopen(finding)}
                        disabled={reopenFinding.isPending}
                      >
                        <RotateCcw className="h-3 w-3" />
                        Reopen
                      </Button>
                    ) : null}
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </Card>

      <Card className="overflow-hidden">
        <div className="flex items-center justify-between border-b border-border/60 px-4 py-3">
          <div>
            <h2 className="text-sm font-semibold tracking-tight">Scan history</h2>
            <p className="text-[11px] text-muted-foreground">
              Manual, scheduled, and GitHub webhook scans.
            </p>
          </div>
          {scans.isFetching ? (
            <Loader2 className="h-3.5 w-3.5 animate-spin text-muted-foreground" />
          ) : null}
        </div>
        {(scans.data ?? []).length === 0 ? (
          <div className="px-4 py-8 text-center text-[12px] text-muted-foreground">
            No scans yet. Select a project and run a scan to get started.
          </div>
        ) : (
          <div>
            {(scans.data ?? []).map((scan) => (
              <ScanRow key={scan.scan_id} scan={scan} />
            ))}
          </div>
        )}
      </Card>

      <Dialog
        open={Boolean(selectedFinding)}
        onOpenChange={(open) => {
          if (!open) setSelectedFindingId(null);
        }}
      >
        {selectedFinding ? (
          <DialogContent className="max-w-2xl">
            <DialogHeader>
              <div className="flex flex-wrap items-center gap-1.5">
                <Badge variant={severityVariant(selectedFinding.severity)}>
                  {selectedFinding.severity}
                </Badge>
                <Badge variant={statusVariant(selectedFinding.status)}>
                  {selectedFinding.status.replace("_", " ")}
                </Badge>
                <Badge variant="outline">{selectedFinding.category.replace("_", " ")}</Badge>
                {selectedFinding.source === "llm" ? (
                  <Badge variant="ai">LLM review</Badge>
                ) : null}
              </div>
              <DialogTitle>{selectedFinding.title}</DialogTitle>
              <DialogDescription className="font-mono text-[11px]">
                {selectedFinding.file_path}
                {selectedFinding.line_start ? `:${selectedFinding.line_start}` : ""} ·
                rule {selectedFinding.rule_id} · agent {selectedFinding.agent}
              </DialogDescription>
            </DialogHeader>

            <div className="space-y-4 text-[12px]">
              <div>
                <p className="mono-label mb-1">Explanation</p>
                <p className="leading-5 text-muted-foreground">
                  {selectedFinding.explanation}
                </p>
              </div>
              <div>
                <p className="mono-label mb-1">Evidence (secrets masked)</p>
                <pre className="max-h-40 overflow-auto rounded-lg border border-border/60 bg-background/60 p-3 font-mono text-[11px] leading-5 text-foreground whitespace-pre-wrap">
                  {evidenceExcerpt(selectedFinding)}
                </pre>
              </div>
              {selectedFinding.suggested_fix ? (
                <div>
                  <p className="mono-label mb-1">Suggested fix</p>
                  <p className="leading-5 text-muted-foreground">
                    {selectedFinding.suggested_fix}
                  </p>
                </div>
              ) : null}
              {relatedHistory.length > 0 ? (
                <div>
                  <p className="mono-label mb-1">Related history</p>
                  <div className="space-y-1.5">
                    {relatedHistory.slice(0, 3).map((entry) => (
                      <div
                        key={entry.memory_id}
                        className="flex items-center justify-between gap-2 rounded-lg border border-border/60 bg-surface/30 px-2.5 py-2 text-[11px]"
                      >
                        <span className="min-w-0 truncate">{entry.title}</span>
                        <Badge
                          variant={
                            entry.outcome_score > 0.2
                              ? "success"
                              : entry.outcome_score < -0.2
                                ? "danger"
                                : "outline"
                          }
                        >
                          {entry.source_type.replaceAll("_", " ")} ·{" "}
                          {entry.outcome_score >= 0 ? "+" : ""}
                          {entry.outcome_score.toFixed(2)}
                        </Badge>
                      </div>
                    ))}
                  </div>
                </div>
              ) : null}
              {selectedFinding.pr_url ? (
                <div className="rounded-lg border border-ai/25 bg-ai/5 p-3">
                  <p className="mono-label mb-1">Draft PR</p>
                  <a
                    href={selectedFinding.pr_url}
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex items-center gap-1.5 text-[12px] font-medium text-ai hover:underline"
                  >
                    PR #{selectedFinding.pr_number} · {selectedFinding.fix_status || "open"}
                    <ExternalLink className="h-3 w-3" />
                  </a>
                  <p className="mt-1 text-[11px] text-muted-foreground">
                    CI: {selectedFinding.ci_status || "pending"}
                    {selectedFinding.fix_error ? ` · ${selectedFinding.fix_error}` : ""}
                  </p>
                </div>
              ) : null}
              {selectedFinding.fix_error && !selectedFinding.pr_url ? (
                <div className="rounded-lg border border-critical/25 bg-critical/5 p-3 text-[11px] text-critical">
                  {selectedFinding.fix_error}
                </div>
              ) : null}
              {selectedFinding.decision_reason ? (
                <p className="text-[11px] text-muted-foreground">
                  Decision note: {selectedFinding.decision_reason}
                </p>
              ) : null}
            </div>

            <DialogFooter className="sm:justify-between">
              <div className="flex flex-wrap gap-1.5">
                {canTrigger ? (
                  <>
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() =>
                        void handleFeedback(selectedFinding, "accepted")
                      }
                      disabled={feedbackFinding.isPending}
                    >
                      <ThumbsUp className="h-3.5 w-3.5" />
                      Accept
                    </Button>
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() =>
                        void handleFeedback(selectedFinding, "rejected")
                      }
                      disabled={feedbackFinding.isPending}
                    >
                      <ThumbsDown className="h-3.5 w-3.5" />
                      Reject
                    </Button>
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() =>
                        void handleFeedback(selectedFinding, "false_positive")
                      }
                      disabled={feedbackFinding.isPending}
                    >
                      False positive
                    </Button>
                  </>
                ) : null}
              </div>
              <div className="flex flex-wrap gap-1.5">
                {canTrigger &&
                selectedFinding.auto_fixable &&
                selectedFinding.status === "open" &&
                canAdmin ? (
                  <Button
                    size="sm"
                    onClick={() => void handleDraftPr(selectedFinding)}
                    disabled={createDraftPr.isPending}
                  >
                    <GitPullRequest className="h-3.5 w-3.5" />
                    Open Draft PR
                  </Button>
                ) : null}
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => setSelectedFindingId(null)}
                >
                  Close
                </Button>
              </div>
            </DialogFooter>
          </DialogContent>
        ) : null}
      </Dialog>
    </div>
  );
}
