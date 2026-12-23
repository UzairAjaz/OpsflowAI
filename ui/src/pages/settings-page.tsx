import {
  Activity,
  Database,
  KeyRound,
  ShieldCheck,
  ShieldHalf,
} from "lucide-react";
import { useSearchParams } from "react-router-dom";

import { ErrorState } from "@/components/error-state";
import { PageHeader } from "@/components/page-header";
import { HealthStrip } from "@/components/dashboard/health-strip";
import { AppearancePanel } from "@/components/settings/appearance-panel";
import { GlobalKillSwitchCard } from "@/components/settings/global-kill-switch-card";
import { HealthAgentSwitchCard } from "@/components/settings/health-agent-switch-card";
import { MemorySwitchCard } from "@/components/settings/memory-switch-card";
import { ProfileSettingsPanel } from "@/components/settings/profile-settings-panel";
import { ProjectKillSwitchTable } from "@/components/settings/project-kill-switch-table";
import { TeamPanel } from "@/components/settings/team-panel";
import { WorkspaceDataPanel } from "@/components/settings/workspace-data-panel";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useKillSwitch } from "@/hooks/use-kill-switch";
import { usePrincipal } from "@/hooks/use-principal";
import { API_BASE_URL } from "@/lib/api";
import { canManageWorkspace } from "@/lib/permissions";

const safetyLayers = [
  {
    title: "Environment master",
    description:
      "CODE_FIX_ENABLED is the deployment-level switch. When off, nothing can generate a patch or PR.",
    icon: Activity,
  },
  {
    title: "Global kill switch",
    description:
      "A persistent database setting controlled from this UI. It pauses every project immediately.",
    icon: ShieldHalf,
  },
  {
    title: "Project switch",
    description:
      "Each repository profile can be paused independently without affecting the rest of the workspace.",
    icon: ShieldCheck,
  },
];

const SETTINGS_TABS = [
  "profile",
  "kill-switch",
  "appearance",
  "health",
  "team",
  "safety",
  "data",
] as const;

type SettingsTab = (typeof SETTINGS_TABS)[number];

export function SettingsPage() {
  const killSwitch = useKillSwitch();
  const principal = usePrincipal();
  const [searchParams, setSearchParams] = useSearchParams();
  const requestedTab = searchParams.get("tab");
  const activeTab: SettingsTab = (SETTINGS_TABS as readonly string[]).includes(
    requestedTab ?? "",
  )
    ? (requestedTab as SettingsTab)
    : "kill-switch";
  const canManage = canManageWorkspace(principal.data?.role);
  const activeMembership = principal.data?.memberships?.find(
    (membership) => membership.tenant_id === principal.data?.tenant_id,
  );

  function handleTabChange(value: string) {
    const next = new URLSearchParams(searchParams);
    if (value === "kill-switch") {
      next.delete("tab");
    } else {
      next.set("tab", value);
    }
    setSearchParams(next, { replace: true });
  }

  return (
    <div className="space-y-5">
      <PageHeader
        eyebrow="Control plane"
        title="Settings"
        description="Inspect integration health, manage kill switches, and verify the runtime configuration."
      />

      <Tabs value={activeTab} onValueChange={handleTabChange}>
        <TabsList className="w-full justify-start overflow-x-auto">
          <TabsTrigger value="profile">Profile</TabsTrigger>
          <TabsTrigger value="kill-switch">Kill switches</TabsTrigger>
          <TabsTrigger value="appearance">Appearance</TabsTrigger>
          <TabsTrigger value="health">System health</TabsTrigger>
          <TabsTrigger value="team">Team</TabsTrigger>
          <TabsTrigger value="safety">Safety model</TabsTrigger>
          <TabsTrigger value="data">Data & danger</TabsTrigger>
        </TabsList>

        <TabsContent value="profile" className="space-y-4">
          <ProfileSettingsPanel />
        </TabsContent>

        <TabsContent value="kill-switch" className="space-y-4">
          {killSwitch.isError ? (
            <Card className="p-5">
              <ErrorState
                title="Kill switch unavailable"
                message={
                  killSwitch.error instanceof Error
                    ? killSwitch.error.message
                    : "Could not load the kill-switch state."
                }
                onRetry={() => killSwitch.refetch()}
              />
            </Card>
          ) : (
            <>
              <GlobalKillSwitchCard
                state={killSwitch.data}
                loading={killSwitch.isLoading}
                canManage={canManage}
              />
              <ProjectKillSwitchTable
                state={killSwitch.data}
                loading={killSwitch.isLoading}
                canManage={canManage}
              />
              <HealthAgentSwitchCard canManage={canManage} />
              <MemorySwitchCard canManage={canManage} />
              <p className="px-1 text-[10px] leading-5 text-muted-foreground">
                Effective code fixing requires the environment master switch, the
                global switch, and the project switch to all be enabled.
              </p>
            </>
          )}
        </TabsContent>

        <TabsContent value="appearance" className="space-y-4">
          <AppearancePanel />
        </TabsContent>

        <TabsContent value="health" className="space-y-4">
          <HealthStrip />

          <div className="grid gap-4 lg:grid-cols-2">
            <Card>
              <CardHeader>
                <CardTitle className="flex items-center gap-2">
                  <Database className="h-3.5 w-3.5 text-muted-foreground" />
                  Runtime
                </CardTitle>
              </CardHeader>
              <CardContent className="space-y-3">
                <div className="flex items-center justify-between border-b border-border/50 pb-2.5">
                  <span className="text-[11px] text-muted-foreground">API</span>
                  <span className="max-w-[240px] truncate font-mono text-[10px]">
                    {API_BASE_URL || `${window.location.origin} (proxy)`}
                  </span>
                </div>
                <div className="flex items-center justify-between border-b border-border/50 pb-2.5">
                  <span className="text-[11px] text-muted-foreground">Principal</span>
                  <span className="font-mono text-[10px]">
                    {principal.data?.subject ?? "local"}
                  </span>
                </div>
                <div className="flex items-center justify-between border-b border-border/50 pb-2.5">
                  <span className="text-[11px] text-muted-foreground">Workspace</span>
                  <span className="max-w-[240px] truncate text-[10px]">
                    {activeMembership?.name ?? principal.data?.tenant_id ?? "—"}
                  </span>
                </div>
                <div className="flex items-center justify-between">
                  <span className="text-[11px] text-muted-foreground">Role</span>
                  <Badge variant="outline">{principal.data?.role ?? "admin"}</Badge>
                </div>
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle className="flex items-center gap-2">
                  <KeyRound className="h-3.5 w-3.5 text-muted-foreground" />
                  Authentication
                </CardTitle>
              </CardHeader>
              <CardContent>
                <p className="text-[11px] leading-5 text-muted-foreground">
                  Accounts are protected with Argon2id password hashing, short-lived
                  JWT access tokens, and rotating HttpOnly refresh tokens. Refresh
                  tokens are single-use, and sessions are revoked on logout,
                  password reset, or membership removal.
                </p>
                <div className="mt-3 flex flex-wrap gap-2">
                  <Badge variant="success">Argon2id hashing</Badge>
                  <Badge variant="outline">JWT access tokens</Badge>
                  <Badge variant="outline">Rotating refresh tokens</Badge>
                  <Badge variant="outline">Tenant scoped</Badge>
                </div>
              </CardContent>
            </Card>
          </div>
        </TabsContent>

        <TabsContent value="team" className="space-y-4">
          <TeamPanel />
        </TabsContent>

        <TabsContent value="safety" className="space-y-4">
          <Card>
            <CardHeader>
              <CardTitle>Three independent safety layers</CardTitle>
              <p className="mt-1 text-[11px] text-muted-foreground">
                OpsFlow is designed to fail closed. A patch never reaches GitHub
                unless every layer and every validation check succeeds.
              </p>
            </CardHeader>
            <CardContent>
              <div className="grid gap-3 md:grid-cols-3">
                {safetyLayers.map((layer, index) => {
                  const Icon = layer.icon;
                  return (
                    <div
                      key={layer.title}
                      className="rounded-xl border border-border/60 bg-surface/30 p-4"
                    >
                      <div className="flex items-center justify-between">
                        <span className="flex h-9 w-9 items-center justify-center rounded-lg border border-border/60 bg-card text-muted-foreground">
                          <Icon className="h-4 w-4" />
                        </span>
                        <span className="font-mono text-[10px] text-muted-foreground/50">
                          0{index + 1}
                        </span>
                      </div>
                      <p className="mt-4 text-[13px] font-medium">{layer.title}</p>
                      <p className="mt-1 text-[11px] leading-5 text-muted-foreground">
                        {layer.description}
                      </p>
                    </div>
                  );
                })}
              </div>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>What happens before a Draft PR</CardTitle>
            </CardHeader>
            <CardContent>
              <div className="space-y-2">
                {[
                  "The incident must resolve a target branch and a deployed commit.",
                  "The patch is generated locally with Ollama and validated in isolation.",
                  "git apply, Python compile, Ruff, and a secret scan must pass.",
                  "The project test command runs in a disposable git worktree.",
                  "A human reviews the Draft PR on GitHub; OpsFlow never merges.",
                ].map((step, index) => (
                  <div
                    key={step}
                    className="flex items-start gap-2.5 rounded-lg border border-border/50 bg-surface/25 px-3 py-2"
                  >
                    <span className="mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full border border-border/70 font-mono text-[9px] text-muted-foreground">
                      {index + 1}
                    </span>
                    <span className="text-[11px] leading-5 text-muted-foreground">
                      {step}
                    </span>
                  </div>
                ))}
              </div>
            </CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="data" className="space-y-4">
          <WorkspaceDataPanel />
        </TabsContent>
      </Tabs>
    </div>
  );
}
