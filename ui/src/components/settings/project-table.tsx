import {
  ArrowUpRight,
  ExternalLink,
  FolderGit2,
  GitBranch,
  Pencil,
  Plus,
  Radio,
  Route,
  TerminalSquare,
  Trash2,
} from "lucide-react";
import { useState } from "react";

import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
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
import { Skeleton } from "@/components/ui/skeleton";
import { Spinner } from "@/components/ui/spinner";
import { useDeleteProject } from "@/hooks/use-projects";
import { formatDateTime, formatRelative } from "@/lib/format";
import { notifyError, notifySuccess } from "@/lib/toast";
import type { Project } from "@/types/api";

type ProjectTableProps = {
  projects: Project[];
  loading?: boolean;
  error?: Error | null;
  canManage: boolean;
  onRetry?: () => void;
  onAdd: () => void;
  onEdit: (project: Project) => void;
};

function codeFixBadge(project: Project) {
  if (!project.enabled) {
    return <Badge variant="outline">Project off</Badge>;
  }
  if (!project.code_fix_enabled) {
    return <Badge variant="warning">Paused</Badge>;
  }
  if (!project.effective_code_fix_enabled) {
    return <Badge variant="outline">Global paused</Badge>;
  }
  return <Badge variant="success">Active</Badge>;
}

function fallbackLabel(fallback: Project["routing_fallback"]): string {
  switch (fallback) {
    case "manual_review":
      return "manual review";
    case "analysis_only":
      return "analysis only";
    default:
      return "project branch";
  }
}

function routeSummary(project: Project): string {
  const count = project.routes?.length ?? 0;
  return `${count} route${count === 1 ? "" : "s"} · fallback ${fallbackLabel(
    project.routing_fallback,
  )}`;
}

export function ProjectTable({
  projects,
  loading = false,
  error,
  canManage,
  onRetry,
  onAdd,
  onEdit,
}: ProjectTableProps) {
  const [pendingDelete, setPendingDelete] = useState<Project | null>(null);
  const deleteProject = useDeleteProject();

  async function handleDelete() {
    if (!pendingDelete) return;
    try {
      await deleteProject.mutateAsync(pendingDelete.mapping_id);
      notifySuccess(`Deleted ${pendingDelete.service}.`);
      setPendingDelete(null);
    } catch (deleteError) {
      notifyError(
        deleteError instanceof Error
          ? deleteError.message
          : "Could not delete the project.",
      );
    }
  }

  if (error) {
    return (
      <Card className="p-5">
        <ErrorState
          title="Project profiles unavailable"
          message={error.message}
          onRetry={onRetry}
        />
      </Card>
    );
  }

  if (loading) {
    return (
      <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
        {Array.from({ length: 3 }).map((_, index) => (
          <Skeleton key={index} className="h-[230px] w-full rounded-2xl" />
        ))}
      </div>
    );
  }

  if (projects.length === 0) {
    return (
      <Card className="p-5">
        <EmptyState
          icon={FolderGit2}
          title="No project profiles yet"
          description="Add the repository OpsFlow should inspect. The first profile also creates its tenant."
          action={
            canManage ? (
              <Button size="sm" onClick={onAdd}>
                <Plus className="h-3.5 w-3.5" />
                Add your first project
              </Button>
            ) : undefined
          }
        />
      </Card>
    );
  }

  return (
    <>
      <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
        {projects.map((project) => (
          <Card
            key={project.mapping_id}
            className="group flex flex-col overflow-hidden transition-colors hover:border-border"
          >
            <div className="flex items-start justify-between gap-3 border-b border-border/50 bg-surface/25 px-4 py-3.5">
              <div className="flex min-w-0 items-center gap-2.5">
                <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl border border-primary/20 bg-primary/10 text-primary">
                  <FolderGit2 className="h-4 w-4" />
                </div>
                <div className="min-w-0">
                  <p className="truncate text-[13px] font-semibold">
                    {project.service}
                  </p>
                  <p className="truncate text-[10px] text-muted-foreground">
                    {project.tenant_id} · {project.language}
                  </p>
                </div>
              </div>
              {codeFixBadge(project)}
            </div>

            <div className="flex-1 px-4 py-3.5">
              <a
                href={project.repo_url}
                target="_blank"
                rel="noreferrer"
                className="inline-flex max-w-full items-center gap-1 truncate text-[11px] text-muted-foreground transition-colors hover:text-foreground hover:underline"
              >
                <span className="truncate">{project.repo_full_name}</span>
                <ExternalLink className="h-3 w-3 shrink-0" />
              </a>

              <div className="mt-3 grid grid-cols-2 gap-2">
                <div className="rounded-lg border border-border/50 bg-surface/25 p-2.5">
                  <p className="mono-label">Target branch</p>
                  <p className="mt-1 inline-flex items-center gap-1 font-mono text-[10px]">
                    <GitBranch className="h-3 w-3 text-primary" />
                    {project.target_branch}
                  </p>
                </div>
                <div className="rounded-lg border border-border/50 bg-surface/25 p-2.5">
                  <p className="mono-label">Routes</p>
                  <p className="mt-1 text-[11px] font-medium">
                    {project.routes?.length ?? 0} mapped
                  </p>
                </div>
              </div>

              <div className="mt-3 space-y-1.5">
                {project.routes?.slice(0, 2).map((route) => (
                  <div
                    key={route.route_id}
                    className="flex items-center gap-1.5 rounded-md border border-border/40 bg-card/50 px-2 py-1"
                  >
                    <Route className="h-2.5 w-2.5 shrink-0 text-muted-foreground" />
                    <span
                      className="truncate font-mono text-[9px] text-muted-foreground"
                      title={route.source_log_group}
                    >
                      {route.source_log_group}
                    </span>
                    <span className="ml-auto shrink-0 font-mono text-[9px] text-foreground/70">
                      {route.target_branch}
                    </span>
                  </div>
                ))}
                {!project.routes?.length ? (
                  <p className="text-[10px] text-muted-foreground">
                    No environment routes yet.
                  </p>
                ) : null}
                {(project.routes?.length ?? 0) > 2 ? (
                  <p className="text-[9px] text-muted-foreground">
                    +{(project.routes?.length ?? 0) - 2} more route
                    {(project.routes?.length ?? 0) - 2 === 1 ? "" : "s"}
                  </p>
                ) : null}
              </div>

              <div className="mt-3 flex items-center gap-1.5 text-[10px] text-muted-foreground">
                <TerminalSquare className="h-3 w-3 shrink-0" />
                <span className="truncate font-mono">
                  {project.test_command || "No test command configured"}
                </span>
              </div>

              <p className="mt-2 text-[9px] text-muted-foreground/60">
                {routeSummary(project)} · updated {formatDateTime(project.updated_at)}
              </p>

              <div className="mt-2.5 flex flex-wrap items-center gap-2 border-t border-border/40 pt-2.5">
                <Badge
                  variant={
                    project.ingestion_status === "ok"
                      ? "success"
                      : project.ingestion_status === "error" ||
                          project.ingestion_status === "missing_credentials"
                        ? "danger"
                        : "outline"
                  }
                  title={project.ingestion_last_error ?? undefined}
                >
                  <Radio className="h-2.5 w-2.5" />
                  {project.ingestion_status ?? "pending"}
                </Badge>
                <span className="text-[9px] text-muted-foreground">
                  {project.ingestion_mode === "legacy_sqs"
                    ? "Legacy SQS"
                    : "CloudWatch poll"}
                  {project.last_ingested_at
                    ? ` · ${formatRelative(project.last_ingested_at)}`
                    : ""}
                </span>
              </div>
            </div>

            <div className="flex items-center justify-between border-t border-border/50 px-3 py-2">
              <Button asChild variant="ghost" size="sm">
                <a href={project.repo_url} target="_blank" rel="noreferrer">
                  Repository
                  <ArrowUpRight className="h-3 w-3" />
                </a>
              </Button>
              {canManage ? (
                <div className="flex items-center gap-1">
                  <Button
                    variant="ghost"
                    size="sm"
                    onClick={() => onEdit(project)}
                    title="Edit project"
                  >
                    <Pencil className="h-3.5 w-3.5" />
                    Edit
                  </Button>
                  <Button
                    variant="ghost"
                    size="icon"
                    onClick={() => setPendingDelete(project)}
                    title="Delete project"
                    aria-label={`Delete ${project.service}`}
                  >
                    <Trash2 className="h-3.5 w-3.5 text-muted-foreground" />
                  </Button>
                </div>
              ) : null}
            </div>
          </Card>
        ))}
      </div>

      {canManage ? (
        <Dialog
          open={Boolean(pendingDelete)}
          onOpenChange={(open) => {
            if (!open) setPendingDelete(null);
          }}
        >
          <DialogContent>
            <DialogHeader>
              <DialogTitle>Delete project profile?</DialogTitle>
              <DialogDescription>
                {pendingDelete
                  ? `This removes the repository mapping for ${pendingDelete.service}. Existing incidents remain, but new alerts will not be linked to this project.`
                  : ""}
              </DialogDescription>
            </DialogHeader>
            <DialogFooter>
              <Button
                variant="outline"
                onClick={() => setPendingDelete(null)}
                disabled={deleteProject.isPending}
              >
                Cancel
              </Button>
              <Button
                variant="destructive"
                onClick={handleDelete}
                disabled={deleteProject.isPending}
              >
                {deleteProject.isPending ? <Spinner /> : null}
                Delete project
              </Button>
            </DialogFooter>
          </DialogContent>
        </Dialog>
      ) : null}
    </>
  );
}
