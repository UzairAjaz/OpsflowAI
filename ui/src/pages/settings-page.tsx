import { Plus } from "lucide-react";
import { useState } from "react";

import { ErrorState } from "@/components/error-state";
import { PageHeader } from "@/components/page-header";
import { GlobalKillSwitchCard } from "@/components/settings/global-kill-switch-card";
import { ProjectFormDialog } from "@/components/settings/project-form-dialog";
import { ProjectKillSwitchTable } from "@/components/settings/project-kill-switch-table";
import { ProjectTable } from "@/components/settings/project-table";
import { Button } from "@/components/ui/button";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useKillSwitch } from "@/hooks/use-kill-switch";
import { useProjects } from "@/hooks/use-projects";
import type { Project } from "@/types/api";

export function SettingsPage() {
  const projects = useProjects();
  const killSwitch = useKillSwitch();
  const [formOpen, setFormOpen] = useState(false);
  const [editingProject, setEditingProject] = useState<Project | null>(null);

  function openCreate() {
    setEditingProject(null);
    setFormOpen(true);
  }

  function openEdit(project: Project) {
    setEditingProject(project);
    setFormOpen(true);
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="Settings"
        description="Manage repository profiles and automated code-fix controls."
        actions={
          <Button size="sm" onClick={openCreate}>
            <Plus className="h-3.5 w-3.5" />
            Add project
          </Button>
        }
      />

      <Tabs defaultValue="projects">
        <TabsList>
          <TabsTrigger value="projects">Project profiles</TabsTrigger>
          <TabsTrigger value="kill-switch">Kill switch</TabsTrigger>
        </TabsList>

        <TabsContent value="projects">
          <ProjectTable
            projects={projects.data ?? []}
            loading={projects.isLoading}
            error={projects.error instanceof Error ? projects.error : null}
            onRetry={() => projects.refetch()}
            onAdd={openCreate}
            onEdit={openEdit}
          />
        </TabsContent>

        <TabsContent value="kill-switch" className="space-y-4">
          {killSwitch.isError ? (
            <ErrorState
              title="Kill switch unavailable"
              message={
                killSwitch.error instanceof Error
                  ? killSwitch.error.message
                  : "Could not load the kill-switch state."
              }
              onRetry={() => killSwitch.refetch()}
            />
          ) : (
            <>
              <GlobalKillSwitchCard
                state={killSwitch.data}
                loading={killSwitch.isLoading}
              />
              <ProjectKillSwitchTable
                state={killSwitch.data}
                loading={killSwitch.isLoading}
              />
              <p className="px-1 text-[11px] leading-5 text-muted-foreground">
                Effective code fix requires the environment master switch, the
                global switch, and the project switch to all be enabled.
              </p>
            </>
          )}
        </TabsContent>
      </Tabs>

      <ProjectFormDialog
        open={formOpen}
        onOpenChange={(open) => {
          setFormOpen(open);
          if (!open) setEditingProject(null);
        }}
        project={editingProject}
      />
    </div>
  );
}
