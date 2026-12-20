import {
  CircleCheck,
  FolderGit2,
  GitBranch,
  Route,
  ShieldOff,
} from "lucide-react";
import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";

import { PageHeader } from "@/components/page-header";
import { ProjectFormDialog } from "@/components/settings/project-form-dialog";
import { ProjectTable } from "@/components/settings/project-table";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { usePrincipal } from "@/hooks/use-principal";
import { useProjects } from "@/hooks/use-projects";
import { canManageWorkspace } from "@/lib/permissions";
import { cn } from "@/lib/utils";
import type { Project } from "@/types/api";

function Stat({
  label,
  value,
  icon: Icon,
  tone = "neutral",
}: {
  label: string;
  value: number;
  icon: typeof FolderGit2;
  tone?: "neutral" | "positive" | "warning" | "ai";
}) {
  return (
    <div className="flex items-center gap-3 rounded-xl border border-border/60 bg-surface/30 px-3 py-2.5">
      <span
        className={cn(
          "flex h-8 w-8 items-center justify-center rounded-lg border",
          tone === "neutral" && "border-border/60 bg-card text-muted-foreground",
          tone === "positive" && "border-success/20 bg-success/10 text-success",
          tone === "warning" && "border-warning/20 bg-warning/10 text-warning",
          tone === "ai" &&
    "border-ai/20 bg-ai/10 text-ai shadow-[0_0_16px_hsl(var(--primary)/0.12)]",
        )}
      >
        <Icon className="h-3.5 w-3.5" />
      </span>
      <div>
        <p className="mono-label">{label}</p>
        <p className="mt-0.5 font-mono text-lg font-semibold tabular-nums">
          {value}
        </p>
      </div>
    </div>
  );
}

export function ProjectsPage() {
  const projects = useProjects();
  const principal = usePrincipal();
  const canManage = canManageWorkspace(principal.data?.role);
  const [searchParams, setSearchParams] = useSearchParams();
  const [formOpen, setFormOpen] = useState(false);
  const [editingProject, setEditingProject] = useState<Project | null>(null);

  useEffect(() => {
    if (!canManage) {
      setFormOpen(false);
      setEditingProject(null);
      return;
    }
    if (searchParams.get("new") === "1") {
      setEditingProject(null);
      setFormOpen(true);
    }
  }, [searchParams, canManage]);

  const data = projects.data ?? [];
  const routeCount = data.reduce(
    (total, project) => total + (project.routes?.length ?? 0),
    0,
  );
  const activeFixes = data.filter(
    (project) => project.effective_code_fix_enabled,
  ).length;
  const pausedFixes = data.filter(
    (project) => !project.effective_code_fix_enabled,
  ).length;

  function openCreate() {
    if (!canManage) return;
    setEditingProject(null);
    setFormOpen(true);
  }

  function openEdit(project: Project) {
    if (!canManage) return;
    setEditingProject(project);
    setFormOpen(true);
  }

  function onFormOpenChange(open: boolean) {
    setFormOpen(open);
    if (!open) {
      setEditingProject(null);
      if (searchParams.get("new")) {
        const next = new URLSearchParams(searchParams);
        next.delete("new");
        setSearchParams(next, { replace: true });
      }
    }
  }

  return (
    <div className="space-y-5">
      <PageHeader
        eyebrow="Repository control plane"
        title="Projects"
        description="Connect repositories, configure environment routing, and control automated code fixes per project."
        actions={
          canManage ? (
            <Button size="sm" onClick={openCreate}>
              <FolderGit2 className="h-3.5 w-3.5" />
              Add project
            </Button>
          ) : undefined
        }
      />

      <div className="grid grid-cols-2 gap-2.5 lg:grid-cols-4">
        <Stat label="Projects" value={data.length} icon={FolderGit2} tone="ai" />
        <Stat label="Environment routes" value={routeCount} icon={Route} />
        <Stat
          label="Code fixes active"
          value={activeFixes}
          icon={CircleCheck}
          tone="positive"
        />
        <Stat
          label="Paused or blocked"
          value={pausedFixes}
          icon={ShieldOff}
          tone="warning"
        />
      </div>

      <ProjectTable
        projects={data}
        loading={projects.isLoading}
        error={projects.error instanceof Error ? projects.error : null}
        canManage={canManage}
        onRetry={() => projects.refetch()}
        onAdd={openCreate}
        onEdit={openEdit}
      />

      <Card className="p-5">
        <div className="flex items-start gap-3">
          <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl border border-info/20 bg-info/10 text-info">
            <GitBranch className="h-4 w-4" />
          </div>
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-sm font-semibold">Environment routing</h2>
              <Badge variant="info">exact log group → branch</Badge>
            </div>
            <p className="mt-1.5 max-w-3xl text-[11px] leading-5 text-muted-foreground">
              Each project can map multiple CloudWatch log groups to different
              Git branches. OpsFlow snapshots the resolved branch on the incident,
              so editing a route never retargets an in-flight Draft PR. When no
              route matches, the project fallback policy decides whether to use
              the default branch, hold for manual review, or stay analysis-only.
            </p>
          </div>
        </div>
      </Card>

      {canManage ? (
        <ProjectFormDialog
          open={formOpen}
          onOpenChange={onFormOpenChange}
          project={editingProject}
        />
      ) : null}
    </div>
  );
}
