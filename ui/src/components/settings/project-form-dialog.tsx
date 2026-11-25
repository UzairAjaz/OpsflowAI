import { type FormEvent, useEffect, useState } from "react";
import { toast } from "sonner";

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
import { Spinner } from "@/components/ui/spinner";
import { Switch } from "@/components/ui/switch";
import { useCreateProject, useUpdateProject } from "@/hooks/use-projects";
import type { Project, ProjectCreate, ProjectUpdate } from "@/types/api";

type ProjectFormValues = {
  tenant_id: string;
  service: string;
  repo_url: string;
  base_branch: string;
  test_command: string;
  local_repo_root: string;
  log_group: string;
  enabled: boolean;
  code_fix_enabled: boolean;
};

function emptyValues(): ProjectFormValues {
  return {
    tenant_id: "retriva",
    service: "",
    repo_url: "",
    base_branch: "main",
    test_command: "",
    local_repo_root: "",
    log_group: "",
    enabled: true,
    code_fix_enabled: true,
  };
}

function valuesFromProject(project: Project): ProjectFormValues {
  return {
    tenant_id: project.tenant_id,
    service: project.service,
    repo_url: project.repo_url || project.repo_full_name,
    base_branch: project.base_branch,
    test_command: project.test_command ?? "",
    local_repo_root: project.local_repo_root ?? "",
    log_group: project.log_group ?? "",
    enabled: project.enabled,
    code_fix_enabled: project.code_fix_enabled,
  };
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
  const createProject = useCreateProject();
  const updateProject = useUpdateProject();
  const editing = Boolean(project);
  const pending = createProject.isPending || updateProject.isPending;

  useEffect(() => {
    if (!open) return;
    setValues(project ? valuesFromProject(project) : emptyValues());
  }, [open, project]);

  function setValue<K extends keyof ProjectFormValues>(
    key: K,
    value: ProjectFormValues[K],
  ) {
    setValues((current) => ({ ...current, [key]: value }));
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (
      !values.tenant_id.trim() ||
      !values.service.trim() ||
      !values.repo_url.trim() ||
      !values.base_branch.trim()
    ) {
      toast.error("Tenant, project name, repository, and branch are required.");
      return;
    }

    try {
      if (project) {
        const body: ProjectUpdate = {
          repo_url: values.repo_url.trim(),
          base_branch: values.base_branch.trim(),
          test_command: values.test_command.trim() || null,
          local_repo_root: values.local_repo_root.trim() || null,
          log_group: values.log_group.trim() || null,
          enabled: values.enabled,
          code_fix_enabled: values.code_fix_enabled,
        };
        await updateProject.mutateAsync({ id: project.mapping_id, body });
        toast.success("Project profile updated.");
      } else {
        const body: ProjectCreate = {
          tenant_id: values.tenant_id.trim(),
          service: values.service.trim(),
          repo_url: values.repo_url.trim(),
          base_branch: values.base_branch.trim(),
          test_command: values.test_command.trim() || null,
          local_repo_root: values.local_repo_root.trim() || null,
          log_group: values.log_group.trim() || null,
          enabled: values.enabled,
          code_fix_enabled: values.code_fix_enabled,
        };
        await createProject.mutateAsync(body);
        toast.success("Project profile created.");
      }
      onOpenChange(false);
    } catch (error) {
      toast.error(
        error instanceof Error ? error.message : "Could not save the project.",
      );
    }
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-2xl">
        <form onSubmit={handleSubmit} className="space-y-5">
          <DialogHeader>
            <DialogTitle>
              {editing ? "Edit project profile" : "Add project profile"}
            </DialogTitle>
            <DialogDescription>
              Connect a repository so OpsFlow can fetch code at the incident
              commit and open Draft PRs.
            </DialogDescription>
          </DialogHeader>

          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-1.5">
              <Label htmlFor="project-tenant">Tenant</Label>
              <Input
                id="project-tenant"
                value={values.tenant_id}
                onChange={(event) => setValue("tenant_id", event.target.value)}
                placeholder="retriva"
                disabled={editing}
                autoComplete="off"
              />
              <p className="text-[11px] text-muted-foreground">
                {editing
                  ? "Tenant cannot be changed after creation."
                  : "The tenant is created automatically if it does not exist."}
              </p>
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="project-service">Project name</Label>
              <Input
                id="project-service"
                value={values.service}
                onChange={(event) => setValue("service", event.target.value)}
                placeholder="retriva-api"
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
                placeholder="https://github.com/UzairAjaz/Retriva-AI"
                spellCheck={false}
                autoComplete="off"
              />
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="project-branch">Base branch</Label>
              <Input
                id="project-branch"
                value={values.base_branch}
                onChange={(event) => setValue("base_branch", event.target.value)}
                placeholder="main"
                spellCheck={false}
                autoComplete="off"
              />
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="project-log-group">CloudWatch log group</Label>
              <Input
                id="project-log-group"
                value={values.log_group}
                onChange={(event) => setValue("log_group", event.target.value)}
                placeholder="/opsflow/retriva-api"
                spellCheck={false}
                autoComplete="off"
              />
            </div>

            <div className="space-y-1.5 sm:col-span-2">
              <Label htmlFor="project-test-command">Test command</Label>
              <Input
                id="project-test-command"
                value={values.test_command}
                onChange={(event) => setValue("test_command", event.target.value)}
                placeholder="python -m pytest tests/test_usage.py"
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
                placeholder="C:\Users\RQ\Documents\Retriva-AI"
                spellCheck={false}
                autoComplete="off"
              />
              <p className="text-[11px] text-muted-foreground">
                Required for local code-fix execution and test runs.
              </p>
            </div>
          </div>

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
