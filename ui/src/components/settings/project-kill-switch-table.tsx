import { Layers } from "lucide-react";
import { useState } from "react";

import { EmptyState } from "@/components/empty-state";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { TableSkeleton } from "@/components/ui/skeletons";
import { Switch } from "@/components/ui/switch";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { KillSwitchDialog } from "@/components/settings/kill-switch-dialog";
import { useUpdateProjectKillSwitch } from "@/hooks/use-kill-switch";
import { notifyError, notifySuccess } from "@/lib/toast";
import type { KillSwitchState, ProjectKillSwitch } from "@/types/api";

type Target = {
  project: ProjectKillSwitch;
  enabled: boolean;
};

type ProjectKillSwitchTableProps = {
  state: KillSwitchState | undefined;
  loading?: boolean;
  canManage: boolean;
};

function effectiveBadge(state: KillSwitchState, project: ProjectKillSwitch) {
  if (!project.enabled) {
    return <Badge variant="outline">Project off</Badge>;
  }
  if (!state.global_effective) {
    return <Badge variant="outline">Global paused</Badge>;
  }
  if (project.effective_enabled && project.code_fix_enabled) {
    return <Badge variant="success">Active</Badge>;
  }
  return <Badge variant="warning">Paused</Badge>;
}

export function ProjectKillSwitchTable({
  state,
  loading = false,
  canManage,
}: ProjectKillSwitchTableProps) {
  const update = useUpdateProjectKillSwitch();
  const [target, setTarget] = useState<Target | null>(null);
  const enabling = target?.enabled === true;

  async function handleConfirm(reason: string) {
    if (!target) return;
    try {
      await update.mutateAsync({
        id: target.project.mapping_id,
        enabled: target.enabled,
        reason,
      });
      notifySuccess(
        target.enabled
          ? `Code fixes enabled for ${target.project.service}.`
          : `Code fixes paused for ${target.project.service}.`,
      );
    } catch (error) {
      notifyError(
        error instanceof Error ? error.message : "Could not update the project.",
      );
      throw error;
    }
  }

  return (
    <>
      <Card>
        <CardHeader>
          <CardTitle>Per-project switches</CardTitle>
          <p className="mt-1 text-xs text-muted-foreground">
            Each project also inherits the global and environment switches.
          </p>
        </CardHeader>
        <CardContent className="p-0">
          {loading || !state ? (
            <TableSkeleton rows={3} columns={5} showHeader={false} />
          ) : state.projects.length === 0 ? (
            <div className="p-5">
              <EmptyState
                icon={Layers}
                title="No projects to configure"
                description="Add a project profile first. Its code-fix switch will appear here."
              />
            </div>
          ) : (
            <>
              <div className="hidden lg:block">
                <Table className="min-w-[760px]">
                  <TableHeader>
                    <TableRow>
                      <TableHead className="w-[300px]">Project</TableHead>
                      <TableHead className="w-[160px]">Project enabled</TableHead>
                      <TableHead className="w-[140px]">Code fix</TableHead>
                      <TableHead className="w-[140px]">Effective</TableHead>
                      {canManage ? (
                        <TableHead className="w-[80px] text-right">
                          Switch
                        </TableHead>
                      ) : null}
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {state.projects.map((project) => (
                      <TableRow key={project.mapping_id}>
                        <TableCell>
                          <div className="font-medium">{project.service}</div>
                          <div className="mt-0.5 text-[11px] text-muted-foreground">
                            {project.tenant_id}
                          </div>
                        </TableCell>
                        <TableCell>
                          <Badge
                            variant={project.enabled ? "success" : "outline"}
                          >
                            {project.enabled ? "Enabled" : "Disabled"}
                          </Badge>
                        </TableCell>
                        <TableCell>
                          <Badge
                            variant={
                              project.code_fix_enabled ? "success" : "warning"
                            }
                          >
                            {project.code_fix_enabled ? "Enabled" : "Paused"}
                          </Badge>
                        </TableCell>
                        <TableCell>{effectiveBadge(state, project)}</TableCell>
                        {canManage ? (
                          <TableCell>
                            <div className="flex justify-end">
                              <Switch
                                checked={project.code_fix_enabled}
                                disabled={!project.enabled || update.isPending}
                                onCheckedChange={(checked) =>
                                  setTarget({ project, enabled: checked })
                                }
                                aria-label={`Toggle code fixes for ${project.service}`}
                              />
                            </div>
                          </TableCell>
                        ) : null}
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </div>

              <div className="divide-y lg:hidden">
                {state.projects.map((project) => (
                  <div key={project.mapping_id} className="px-4 py-4">
                    <div className="flex items-start justify-between gap-3">
                      <div className="min-w-0">
                        <p className="truncate text-sm font-medium">
                          {project.service}
                        </p>
                        <p className="mt-0.5 text-[11px] text-muted-foreground">
                          {project.tenant_id}
                        </p>
                      </div>
                      {effectiveBadge(state, project)}
                    </div>

                    {canManage ? (
                      <div className="mt-3 flex items-center justify-between gap-3 rounded-md border p-3">
                        <div>
                          <p className="text-xs font-medium">Code fixes</p>
                          <p className="mt-0.5 text-[11px] text-muted-foreground">
                            Project {project.enabled ? "enabled" : "disabled"} ·{" "}
                            {project.code_fix_enabled ? "active" : "paused"}
                          </p>
                        </div>
                        <Switch
                          checked={project.code_fix_enabled}
                          disabled={!project.enabled || update.isPending}
                          onCheckedChange={(checked) =>
                            setTarget({ project, enabled: checked })
                          }
                          aria-label={`Toggle code fixes for ${project.service}`}
                        />
                      </div>
                    ) : null}
                  </div>
                ))}
              </div>
            </>
          )}
        </CardContent>
      </Card>

      {canManage ? (
        <KillSwitchDialog
          open={target !== null}
          onOpenChange={(open) => {
            if (!open) setTarget(null);
          }}
          title={
            enabling
              ? `Enable code fixes for ${target?.project.service ?? "this project"}?`
              : `Pause code fixes for ${target?.project.service ?? "this project"}?`
          }
          description={
            enabling
              ? "The project will be eligible for patches and Draft PRs when the global switch is active."
              : "Alerts for this project will continue to be ingested, but no patch or Draft PR will be created."
          }
          actionLabel={enabling ? "Enable code fixes" : "Pause code fixes"}
          destructive={!enabling}
          pending={update.isPending}
          onConfirm={handleConfirm}
        />
      ) : null}
    </>
  );
}
