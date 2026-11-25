import {
  ExternalLink,
  FolderGit2,
  Pencil,
  Plus,
  Trash2,
} from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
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
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { useDeleteProject } from "@/hooks/use-projects";
import { formatDateTime } from "@/lib/format";
import type { Project } from "@/types/api";

type ProjectTableProps = {
  projects: Project[];
  loading?: boolean;
  error?: Error | null;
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
    return <Badge variant="outline">Disabled globally</Badge>;
  }
  return <Badge variant="success">Enabled</Badge>;
}

export function ProjectTable({
  projects,
  loading = false,
  error,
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
      toast.success(`Deleted ${pendingDelete.service}.`);
      setPendingDelete(null);
    } catch (deleteError) {
      toast.error(
        deleteError instanceof Error
          ? deleteError.message
          : "Could not delete the project.",
      );
    }
  }

  return (
    <>
      <Card>
        <CardHeader>
          <CardTitle>Project profiles</CardTitle>
          <p className="mt-1 text-xs text-muted-foreground">
            {projects.length} configured
          </p>
        </CardHeader>
        <CardContent className="p-0">
          {error ? (
            <div className="p-5">
              <ErrorState
                title="Project profiles unavailable"
                message={error.message}
                onRetry={onRetry}
              />
            </div>
          ) : loading ? (
            <div className="space-y-3 p-5">
              {Array.from({ length: 3 }).map((_, index) => (
                <Skeleton key={index} className="h-10 w-full" />
              ))}
            </div>
          ) : projects.length === 0 ? (
            <div className="p-5">
              <EmptyState
                icon={FolderGit2}
                title="No project profiles yet"
                description="Add the repository OpsFlow should inspect. The first profile also creates its tenant."
                action={
                  <Button size="sm" onClick={onAdd}>
                    <Plus className="h-3.5 w-3.5" />
                    Add your first project
                  </Button>
                }
              />
            </div>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead className="w-[260px]">Project</TableHead>
                  <TableHead>Repository</TableHead>
                  <TableHead className="w-[100px]">Branch</TableHead>
                  <TableHead className="w-[280px]">Test command</TableHead>
                  <TableHead className="w-[120px]">Code fix</TableHead>
                  <TableHead className="w-[90px] text-right">Actions</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {projects.map((project) => (
                  <TableRow key={project.mapping_id}>
                    <TableCell>
                      <div className="font-medium">{project.service}</div>
                      <div className="mt-0.5 text-[11px] text-muted-foreground">
                        {project.tenant_id} · updated {formatDateTime(project.updated_at)}
                      </div>
                    </TableCell>
                    <TableCell>
                      <a
                        href={project.repo_url}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex items-center gap-1 text-xs hover:underline"
                      >
                        {project.repo_full_name}
                        <ExternalLink className="h-3 w-3 text-muted-foreground" />
                      </a>
                    </TableCell>
                    <TableCell>
                      <span className="font-mono text-[11px]">{project.base_branch}</span>
                    </TableCell>
                    <TableCell>
                      {project.test_command ? (
                        <span
                          className="block max-w-[240px] truncate font-mono text-[11px] text-muted-foreground"
                          title={project.test_command}
                        >
                          {project.test_command}
                        </span>
                      ) : (
                        <span className="text-[11px] text-muted-foreground">Not set</span>
                      )}
                    </TableCell>
                    <TableCell>{codeFixBadge(project)}</TableCell>
                    <TableCell>
                      <div className="flex justify-end gap-1">
                        <Button
                          variant="ghost"
                          size="icon"
                          title="Edit project"
                          onClick={() => onEdit(project)}
                        >
                          <Pencil className="h-3.5 w-3.5" />
                        </Button>
                        <Button
                          variant="ghost"
                          size="icon"
                          title="Delete project"
                          onClick={() => setPendingDelete(project)}
                        >
                          <Trash2 className="h-3.5 w-3.5 text-muted-foreground" />
                        </Button>
                      </div>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>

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
    </>
  );
}
