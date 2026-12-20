import { Activity, GitBranch, Plus, ShieldCheck, Trash2 } from "lucide-react";
import { type FormEvent, useEffect, useState } from "react";

import { Button } from "@/components/ui/button";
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
import { Spinner } from "@/components/ui/spinner";
import { Switch } from "@/components/ui/switch";
import { useCreateProject, useUpdateProject } from "@/hooks/use-projects";
import { usePrincipal } from "@/hooks/use-principal";
import { cn } from "@/lib/utils";
import { notifyError, notifySuccess } from "@/lib/toast";
import type {
  Project,
  ProjectCreate,
  ProjectUpdate,
  RoutingFallback,
} from "@/types/api";

const branchOptions = ["main", "dev", "staging", "develop"];
const logGroupExamples = [
  "/opsflow/api-prod",
  "/opsflow/api-staging",
  "/opsflow/api-dev",
];

type RouteFormValues = {
  key: string;
  source_log_group: string;
  target_branch: string;
  environment: string;
};

type ProjectFormValues = {
  service: string;
  repo_url: string;
  target_branch: string;
  routing_fallback: RoutingFallback;
  routes: RouteFormValues[];
  github_installation_id: string;
  test_command: string;
  local_repo_root: string;
  enabled: boolean;
  code_fix_enabled: boolean;
  health_scan_enabled: boolean;
  health_auto_fix_enabled: boolean;
  health_excluded_paths: string;
  health_severity_threshold: "low" | "medium" | "high" | "critical";
  health_scan_interval_minutes: string;
};

function newRouteKey(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `route-${Date.now()}-${Math.random().toString(36).slice(2)}`;
}

function emptyRoute(targetBranch = "main"): RouteFormValues {
  return {
    key: newRouteKey(),
    source_log_group: "",
    target_branch: targetBranch,
    environment: "",
  };
}

function emptyValues(): ProjectFormValues {
  return {
    service: "",
    repo_url: "",
    target_branch: "main",
    routing_fallback: "project_branch",
    routes: [emptyRoute()],
    github_installation_id: "",
    test_command: "",
    local_repo_root: "",
    enabled: true,
    code_fix_enabled: true,
    health_scan_enabled: false,
    health_auto_fix_enabled: false,
    health_excluded_paths: "",
    health_severity_threshold: "low",
    health_scan_interval_minutes: "1440",
  };
}

function valuesFromProject(project: Project): ProjectFormValues {
  const routes = (project.routes ?? []).map((route) => ({
    key: route.route_id,
    source_log_group: route.source_log_group,
    target_branch: route.target_branch,
    environment: route.environment ?? "",
  }));

  return {
    service: project.service,
    repo_url: project.repo_url || project.repo_full_name,
    target_branch: project.target_branch,
    routing_fallback: project.routing_fallback ?? "project_branch",
    routes: routes.length > 0 ? routes : [emptyRoute(project.target_branch)],
    github_installation_id: project.github_installation_id
      ? String(project.github_installation_id)
      : "",
    test_command: project.test_command ?? "",
    local_repo_root: project.local_repo_root ?? "",
    enabled: project.enabled,
    code_fix_enabled: project.code_fix_enabled,
    health_scan_enabled: project.health_scan_enabled ?? false,
    health_auto_fix_enabled: project.health_auto_fix_enabled ?? false,
    health_excluded_paths: project.health_excluded_paths ?? "",
    health_severity_threshold:
      (project.health_severity_threshold as
        | "low"
        | "medium"
        | "high"
        | "critical"
        | undefined) ?? "low",
    health_scan_interval_minutes: String(
      project.health_scan_interval_minutes ?? 1440,
    ),
  };
}

function routeIsBlank(route: RouteFormValues): boolean {
  return (
    !route.source_log_group.trim() &&
    !route.environment.trim() &&
    (!route.target_branch.trim() || route.target_branch.trim() === "main")
  );
}

type ProjectFormDialogProps = {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  project?: Project | null;
};

export function ProjectFormDialog({
  open,
  onOpenChange,
  project,
}: ProjectFormDialogProps) {
  const [values, setValues] = useState<ProjectFormValues>(emptyValues);
  const principal = usePrincipal();
  const createProject = useCreateProject();
  const updateProject = useUpdateProject();
  const editing = Boolean(project);
  const pending = createProject.isPending || updateProject.isPending;
  const activeMembership = principal.data?.memberships?.find(
    (membership) => membership.tenant_id === principal.data?.tenant_id,
  );
  const workspaceName =
    activeMembership?.name ?? principal.data?.tenant_id ?? "Current workspace";

  useEffect(() => {
    if (!open) return;
    setValues(project ? valuesFromProject(project) : emptyValues());
  }, [open, project]);

  const sourceCounts = new Map<string, number>();
  for (const route of values.routes) {
    const source = route.source_log_group.trim();
    if (source) {
      sourceCounts.set(source, (sourceCounts.get(source) ?? 0) + 1);
    }
  }
  const duplicateSources = new Set(
    Array.from(sourceCounts.entries())
      .filter(([, count]) => count > 1)
      .map(([source]) => source),
  );

  const routeErrors = new Map<string, string>();
  for (const route of values.routes) {
    if (routeIsBlank(route)) continue;
    const source = route.source_log_group.trim();
    const target = route.target_branch.trim();
    if (!source) {
      routeErrors.set(route.key, "Source log group is required.");
    } else if (!target) {
      routeErrors.set(route.key, "Target branch is required.");
    } else if (duplicateSources.has(source)) {
      routeErrors.set(route.key, "This log group is already mapped.");
    }
  }

  const activeRouteCount = values.routes.filter(
    (route) => !routeIsBlank(route),
  ).length;
  const fallbackHint =
    values.routing_fallback === "project_branch"
      ? `Unmatched alerts use ${
          values.target_branch.trim() || "main"
        } as the Draft PR base.`
      : values.routing_fallback === "manual_review"
        ? "Unmatched alerts are ingested with status Awaiting routing. No PR is opened until a reviewer routes them."
        : "Unmatched alerts are ingested and analyzed, but no patch or PR is created.";

  function setValue<K extends keyof ProjectFormValues>(
    key: K,
    value: ProjectFormValues[K],
  ) {
    setValues((current) => ({ ...current, [key]: value }));
  }

  function updateRoute(
    key: string,
    field: "source_log_group" | "target_branch" | "environment",
    value: string,
  ) {
    setValues((current) => ({
      ...current,
      routes: current.routes.map((route) =>
        route.key === key ? { ...route, [field]: value } : route,
      ),
    }));
  }

  function addRoute() {
    setValues((current) => ({
      ...current,
      routes: [
        ...current.routes,
        emptyRoute(current.target_branch || "main"),
      ],
    }));
  }

  function removeRoute(key: string) {
    setValues((current) => ({
      ...current,
      routes: current.routes.filter((route) => route.key !== key),
    }));
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (
      !values.service.trim() ||
      !values.repo_url.trim() ||
      !values.target_branch.trim()
    ) {
      notifyError(
        "Project name, repository, and default target branch are required.",
      );
      return;
    }

    if (routeErrors.size > 0) {
      notifyError("Fix the highlighted environment routes before saving.");
      return;
    }

    const routes = values.routes
      .filter((route) => !routeIsBlank(route))
      .map((route) => ({
        source_log_group: route.source_log_group.trim(),
        target_branch: route.target_branch.trim(),
        environment: route.environment.trim() || null,
      }));

    const installationValue = values.github_installation_id.trim();
    const installationId = installationValue ? Number(installationValue) : null;
    if (
      installationValue &&
      (!Number.isInteger(installationId) || (installationId ?? 0) < 1)
    ) {
      notifyError("GitHub installation ID must be a positive number.");
      return;
    }

    const healthInterval = Number(values.health_scan_interval_minutes);
    if (!Number.isFinite(healthInterval) || healthInterval < 1) {
      notifyError("Health scan interval must be at least 1 minute.");
      return;
    }
    const healthFields = {
      health_scan_enabled: values.health_scan_enabled,
      health_auto_fix_enabled: values.health_auto_fix_enabled,
      health_excluded_paths: values.health_excluded_paths.trim() || null,
      health_severity_threshold: values.health_severity_threshold,
      health_scan_interval_minutes: Math.round(healthInterval),
    };

    try {
      if (project) {
        const body: ProjectUpdate = {
          repo_url: values.repo_url.trim(),
          target_branch: values.target_branch.trim(),
          routing_fallback: values.routing_fallback,
          routes,
          github_installation_id: installationId,
          test_command: values.test_command.trim() || null,
          local_repo_root: values.local_repo_root.trim() || null,
          enabled: values.enabled,
          code_fix_enabled: values.code_fix_enabled,
          ...healthFields,
        };
        await updateProject.mutateAsync({ id: project.mapping_id, body });
        notifySuccess("Project profile updated.");
      } else {
        const body: ProjectCreate = {
          service: values.service.trim(),
          repo_url: values.repo_url.trim(),
          target_branch: values.target_branch.trim(),
          routing_fallback: values.routing_fallback,
          routes,
          github_installation_id: installationId,
          test_command: values.test_command.trim() || null,
          local_repo_root: values.local_repo_root.trim() || null,
          enabled: values.enabled,
          code_fix_enabled: values.code_fix_enabled,
          ...healthFields,
        };
        await createProject.mutateAsync(body);
        notifySuccess("Project profile created.");
      }
      onOpenChange(false);
    } catch (error) {
      notifyError(
        error instanceof Error ? error.message : "Could not save the project.",
      );
    }
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-4xl">
        <form onSubmit={handleSubmit} className="space-y-5">
          <DialogHeader>
            <DialogTitle>
              {editing ? "Edit project profile" : "Add project profile"}
            </DialogTitle>
            <DialogDescription>
              Connect a repository and map CloudWatch log groups to the branches
              where OpsFlow should open Draft PRs.
            </DialogDescription>
          </DialogHeader>

          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-1.5">
              <Label htmlFor="project-workspace">Workspace</Label>
              <Input
                id="project-workspace"
                value={workspaceName}
                readOnly
                aria-readonly="true"
                tabIndex={-1}
                className="cursor-default bg-background/40 text-foreground focus-visible:border-input focus-visible:ring-0"
              />
              <p className="text-[11px] text-muted-foreground">
                Projects are scoped to your signed-in workspace.
              </p>
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="project-service">Project name</Label>
              <Input
                id="project-service"
                value={values.service}
                onChange={(event) => setValue("service", event.target.value)}
                placeholder="e.g., payment-service"
                disabled={editing}
                autoComplete="off"
              />
              <p className="text-[11px] text-muted-foreground">
                Must match the service name in the alert.
              </p>
            </div>

            <div className="space-y-1.5 sm:col-span-2">
              <Label htmlFor="project-repo">Repository URL</Label>
              <Input
                id="project-repo"
                value={values.repo_url}
                onChange={(event) => setValue("repo_url", event.target.value)}
                placeholder="https://github.com/your-org/your-repo"
                spellCheck={false}
                autoComplete="off"
              />
            </div>

            <div className="space-y-1.5 sm:col-span-2">
              <Label htmlFor="project-github-installation">
                GitHub App installation ID (optional)
              </Label>
              <Input
                id="project-github-installation"
                type="number"
                min={1}
                value={values.github_installation_id}
                onChange={(event) =>
                  setValue("github_installation_id", event.target.value)
                }
                placeholder="e.g., 12345678"
                autoComplete="off"
              />
              <p className="text-[11px] text-muted-foreground">
                Use a per-project installation when the repository belongs to a
                different GitHub organization. Leave blank for the deployment-level
                installation.
              </p>
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="project-target-branch">
                Default target branch
              </Label>
              <Input
                id="project-target-branch"
                value={values.target_branch}
                onChange={(event) =>
                  setValue("target_branch", event.target.value)
                }
                placeholder="main"
                list="target-branch-options"
                spellCheck={false}
                autoComplete="off"
              />
              <p className="text-[11px] text-muted-foreground">
                Used when an alert falls back to the project branch.
              </p>
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="project-test-command">Test command</Label>
              <Input
                id="project-test-command"
                value={values.test_command}
                onChange={(event) => setValue("test_command", event.target.value)}
                placeholder="e.g., npm test or python -m pytest"
                spellCheck={false}
                autoComplete="off"
              />
              <p className="text-[11px] text-muted-foreground">
                Executed in a disposable worktree after the patch is applied.
              </p>
            </div>

            <div className="space-y-1.5 sm:col-span-2">
              <Label htmlFor="project-local-root">Local repository path</Label>
              <Input
                id="project-local-root"
                value={values.local_repo_root}
                onChange={(event) =>
                  setValue("local_repo_root", event.target.value)
                }
                placeholder="/path/to/your/local/repo"
                spellCheck={false}
                autoComplete="off"
              />
              <p className="text-[11px] text-muted-foreground">
                Required for local code-fix execution and test runs.
              </p>
            </div>
          </div>

          <div className="space-y-3 rounded-lg border bg-muted/10 p-4">
            <div className="space-y-1">
              <div className="flex items-center gap-2">
                <Activity className="h-4 w-4 text-muted-foreground" />
                <Label className="text-sm">Repository Health Agent</Label>
              </div>
              <p className="max-w-2xl text-[11px] leading-5 text-muted-foreground">
                Proactively scan this repository for secrets, bugs, security
                risks, dependency drift, and test gaps. Auto-fix Draft PRs are
                off unless explicitly enabled and require project tests.
              </p>
            </div>
            <div className="grid gap-3 sm:grid-cols-2">
              <div className="flex items-center justify-between gap-4 rounded-md border bg-card p-3">
                <div>
                  <Label>Scheduled &amp; webhook scans</Label>
                  <p className="mt-1 text-[11px] text-muted-foreground">
                    Run health scans on the configured interval and on push
                    webhooks.
                  </p>
                </div>
                <Switch
                  checked={values.health_scan_enabled}
                  onCheckedChange={(checked) =>
                    setValue("health_scan_enabled", checked)
                  }
                />
              </div>
              <div className="flex items-center justify-between gap-4 rounded-md border bg-card p-3">
                <div>
                  <Label>Auto-fix Draft PRs</Label>
                  <p className="mt-1 text-[11px] text-muted-foreground">
                    Open Draft PRs for allowlisted deterministic fixes after
                    scans (bounded per scan).
                  </p>
                </div>
                <Switch
                  checked={values.health_auto_fix_enabled}
                  onCheckedChange={(checked) =>
                    setValue("health_auto_fix_enabled", checked)
                  }
                />
              </div>
              <div className="space-y-1.5 sm:col-span-2">
                <Label htmlFor="project-health-excluded">
                  Excluded paths{" "}
                  <span className="font-normal text-muted-foreground">
                    (optional)
                  </span>
                </Label>
                <Input
                  id="project-health-excluded"
                  value={values.health_excluded_paths}
                  onChange={(event) =>
                    setValue("health_excluded_paths", event.target.value)
                  }
                  placeholder="vendor/, tests/fixtures/, *.generated.py"
                  spellCheck={false}
                  autoComplete="off"
                />
                <p className="text-[11px] text-muted-foreground">
                  Comma or newline separated globs/prefixes skipped by health
                  scans.
                </p>
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="project-health-threshold">
                  Minimum severity to store
                </Label>
                <Select
                  id="project-health-threshold"
                  value={values.health_severity_threshold}
                  onChange={(event) =>
                    setValue(
                      "health_severity_threshold",
                      event.target.value as
                        | "low"
                        | "medium"
                        | "high"
                        | "critical",
                    )
                  }
                >
                  <option value="low">Low and above</option>
                  <option value="medium">Medium and above</option>
                  <option value="high">High and above</option>
                  <option value="critical">Critical only</option>
                </Select>
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="project-health-interval">
                  Scan interval (minutes)
                </Label>
                <Input
                  id="project-health-interval"
                  type="number"
                  min={1}
                  max={43200}
                  value={values.health_scan_interval_minutes}
                  onChange={(event) =>
                    setValue("health_scan_interval_minutes", event.target.value)
                  }
                  autoComplete="off"
                />
              </div>
            </div>
          </div>

          <div className="space-y-3 rounded-lg border bg-muted/10 p-4">
            <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
              <div className="space-y-1">
                <div className="flex items-center gap-2">
                  <GitBranch className="h-4 w-4 text-muted-foreground" />
                  <Label className="text-sm">Environment Routing</Label>
                  <span className="rounded-full border bg-card px-1.5 py-0.5 text-[10px] tabular-nums text-muted-foreground">
                    {activeRouteCount} route{activeRouteCount === 1 ? "" : "s"}
                  </span>
                </div>
                <p className="max-w-xl text-[11px] leading-5 text-muted-foreground">
                  Map each CloudWatch log group to the branch where OpsFlow
                  should open Draft PRs.
                </p>
              </div>
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={addRoute}
                disabled={values.routes.length >= 50 || pending}
              >
                <Plus className="h-3.5 w-3.5" />
                Add route
              </Button>
            </div>

            {values.routes.length === 0 ? (
              <div className="flex flex-col items-center rounded-md border border-dashed bg-card px-4 py-8 text-center">
                <GitBranch className="h-4 w-4 text-muted-foreground" />
                <p className="mt-2 text-xs font-medium">
                  No explicit routes yet
                </p>
                <p className="mt-1 max-w-sm text-[11px] leading-4 text-muted-foreground">
                  Every alert will use the fallback policy below.
                </p>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  className="mt-3"
                  onClick={addRoute}
                  disabled={pending}
                >
                  <Plus className="h-3.5 w-3.5" />
                  Add route
                </Button>
              </div>
            ) : (
              <>
                <div className="overflow-hidden rounded-md border bg-card">
                  <div className="hidden grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)_140px_36px] gap-2 border-b bg-muted/30 px-3 py-2 text-[10px] font-medium uppercase tracking-wide text-muted-foreground md:grid">
                    <span>Source log group</span>
                    <span>Target branch</span>
                    <span>Environment</span>
                    <span className="sr-only">Remove</span>
                  </div>

                  {values.routes.map((route, index) => {
                    const error = routeErrors.get(route.key);
                    return (
                      <div
                        key={route.key}
                        className="border-b px-3 py-3 last:border-0 md:grid md:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)_140px_36px] md:items-start md:gap-2 md:py-2.5"
                      >
                        <div className="mb-2 flex items-center justify-between md:hidden">
                          <p className="text-[10px] font-medium uppercase tracking-wide text-muted-foreground">
                            Route {index + 1}
                          </p>
                          <Button
                            type="button"
                            variant="ghost"
                            size="icon"
                            aria-label={`Remove route ${index + 1}`}
                            onClick={() => removeRoute(route.key)}
                            disabled={pending}
                          >
                            <Trash2 className="h-3.5 w-3.5 text-muted-foreground" />
                          </Button>
                        </div>

                        <div className="min-w-0 space-y-1">
                          <Label className="text-[11px] md:hidden">
                            Source log group
                          </Label>
                          <Input
                            value={route.source_log_group}
                            onChange={(event) =>
                              updateRoute(
                                route.key,
                                "source_log_group",
                                event.target.value,
                              )
                            }
                            aria-label={`Source log group ${index + 1}`}
                            placeholder="/opsflow/api-prod"
                            list="log-group-options"
                            spellCheck={false}
                            autoComplete="off"
                            className={cn(
                              error &&
                                "border-critical/50 focus-visible:ring-critical/30",
                            )}
                          />
                          {error ? (
                            <p className="text-[10px] text-critical">{error}</p>
                          ) : null}
                        </div>

                        <div className="mt-2 space-y-1 md:mt-0">
                          <Label className="text-[11px] md:hidden">
                            Target branch
                          </Label>
                          <Input
                            value={route.target_branch}
                            onChange={(event) =>
                              updateRoute(
                                route.key,
                                "target_branch",
                                event.target.value,
                              )
                            }
                            aria-label={`Target branch ${index + 1}`}
                            placeholder="main"
                            list="target-branch-options"
                            spellCheck={false}
                            autoComplete="off"
                          />
                        </div>

                        <div className="mt-2 space-y-1 md:mt-0">
                          <Label className="text-[11px] md:hidden">
                            Environment
                          </Label>
                          <Input
                            value={route.environment}
                            onChange={(event) =>
                              updateRoute(
                                route.key,
                                "environment",
                                event.target.value,
                              )
                            }
                            aria-label={`Environment ${index + 1}`}
                            placeholder="prod"
                            autoComplete="off"
                          />
                        </div>

                        <div className="hidden justify-center md:flex">
                          <Button
                            type="button"
                            variant="ghost"
                            size="icon"
                            aria-label={`Remove route ${index + 1}`}
                            onClick={() => removeRoute(route.key)}
                            disabled={pending}
                          >
                            <Trash2 className="h-3.5 w-3.5 text-muted-foreground" />
                          </Button>
                        </div>
                      </div>
                    );
                  })}
                </div>

                <p className="text-[10px] tabular-nums text-muted-foreground">
                  {activeRouteCount}/50 routes
                </p>
              </>
            )}

            <div className="rounded-md border bg-card p-3">
              <div className="flex items-start gap-2.5">
                <ShieldCheck className="mt-0.5 h-3.5 w-3.5 shrink-0 text-muted-foreground" />
                <div className="min-w-0 flex-1 space-y-2">
                  <div>
                    <Label htmlFor="routing-fallback">
                      If an alert&apos;s log group isn&apos;t listed:
                    </Label>
                    <p className="mt-0.5 text-[11px] text-muted-foreground">
                      Choose how OpsFlow handles unmapped log groups.
                    </p>
                  </div>
                  <Select
                    id="routing-fallback"
                    value={values.routing_fallback}
                    onChange={(event) =>
                      setValue(
                        "routing_fallback",
                        event.target.value as RoutingFallback,
                      )
                    }
                  >
                    <option value="project_branch">
                      Use default branch ({values.target_branch.trim() || "main"})
                    </option>
                    <option value="manual_review">
                      Hold for manual routing
                    </option>
                    <option value="analysis_only">
                      Analyze only — never open a PR
                    </option>
                  </Select>
                  <p className="text-[11px] leading-4 text-muted-foreground">
                    {fallbackHint}
                  </p>
                </div>
              </div>
            </div>
          </div>

          <datalist id="target-branch-options">
            {branchOptions.map((branch) => (
              <option key={branch} value={branch} />
            ))}
          </datalist>
          <datalist id="log-group-options">
            {logGroupExamples.map((logGroup) => (
              <option key={logGroup} value={logGroup} />
            ))}
          </datalist>

          <div className="grid gap-3 sm:grid-cols-2">
            <div className="flex items-center justify-between gap-4 rounded-md border p-3">
              <div>
                <Label>Project enabled</Label>
                <p className="mt-1 text-[11px] text-muted-foreground">
                  Allow OpsFlow to use this project.
                </p>
              </div>
              <Switch
                checked={values.enabled}
                onCheckedChange={(checked) => setValue("enabled", checked)}
              />
            </div>

            <div className="flex items-center justify-between gap-4 rounded-md border p-3">
              <div>
                <Label>Code fixes enabled</Label>
                <p className="mt-1 text-[11px] text-muted-foreground">
                  Allow patches and Draft PRs for this project.
                </p>
              </div>
              <Switch
                checked={values.code_fix_enabled}
                onCheckedChange={(checked) =>
                  setValue("code_fix_enabled", checked)
                }
              />
            </div>
          </div>

          <DialogFooter>
            <Button
              type="button"
              variant="outline"
              onClick={() => onOpenChange(false)}
              disabled={pending}
            >
              Cancel
            </Button>
            <Button type="submit" disabled={pending}>
              {pending ? <Spinner /> : null}
              {editing ? "Save changes" : "Create project"}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
