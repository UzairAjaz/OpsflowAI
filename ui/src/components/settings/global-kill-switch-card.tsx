import { ShieldAlert, ShieldCheck } from "lucide-react";
import { useState } from "react";

import { Badge } from "@/components/ui/badge";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";
import { KillSwitchDialog } from "@/components/settings/kill-switch-dialog";
import { useUpdateGlobalKillSwitch } from "@/hooks/use-kill-switch";
import { notifyError, notifySuccess } from "@/lib/toast";
import type { KillSwitchState } from "@/types/api";

type GlobalKillSwitchCardProps = {
  state: KillSwitchState | undefined;
  loading?: boolean;
  canManage: boolean;
};

function StatusBadge({ state }: { state: KillSwitchState }) {
  if (!state.environment_enabled) {
    return <Badge variant="warning">Disabled by environment</Badge>;
  }
  if (state.global_effective) {
    return <Badge variant="success">Active</Badge>;
  }
  return <Badge variant="danger">Paused</Badge>;
}

export function GlobalKillSwitchCard({
  state,
  loading = false,
  canManage,
}: GlobalKillSwitchCardProps) {
  const update = useUpdateGlobalKillSwitch();
  const [targetEnabled, setTargetEnabled] = useState<boolean | null>(null);
  const enabling = targetEnabled === true;

  async function handleConfirm(reason: string) {
    if (targetEnabled === null) return;
    try {
      await update.mutateAsync({ enabled: targetEnabled, reason });
      notifySuccess(
        targetEnabled
          ? "Automated code fixes enabled."
          : "Automated code fixes paused.",
      );
    } catch (error) {
      notifyError(
        error instanceof Error ? error.message : "Could not update the kill switch.",
      );
      throw error;
    }
  }

  if (loading || !state) {
    return (
      <Card>
        <CardHeader>
          <Skeleton className="h-5 w-40" />
          <Skeleton className="mt-2 h-3 w-72" />
        </CardHeader>
        <CardContent className="space-y-3">
          <Skeleton className="h-12 w-full" />
          <Skeleton className="h-12 w-full" />
          <Skeleton className="h-12 w-full" />
        </CardContent>
      </Card>
    );
  }

  return (
    <>
      <Card>
        <CardHeader className="flex-row items-start justify-between space-y-0">
          <div>
            <CardTitle className="flex items-center gap-2">
              {state.global_effective ? (
                <ShieldCheck className="h-4 w-4 text-success" />
              ) : (
                <ShieldAlert className="h-4 w-4 text-warning" />
              )}
              Global kill switch
            </CardTitle>
            <CardDescription className="mt-1">
              Pause all automated code fixes without stopping alert ingestion.
            </CardDescription>
          </div>
          <StatusBadge state={state} />
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="divide-y rounded-md border">
            <div className="flex items-center justify-between gap-4 p-3">
              <div>
                <p className="text-xs font-medium">Environment master</p>
                <p className="mt-0.5 text-[11px] text-muted-foreground">
                  Controlled by CODE_FIX_ENABLED.
                </p>
              </div>
              <Badge variant={state.environment_enabled ? "success" : "warning"}>
                {state.environment_enabled ? "Enabled" : "Disabled"}
              </Badge>
            </div>

            <div className="flex items-center justify-between gap-4 p-3">
              <div>
                <p className="text-xs font-medium">Global code fixes</p>
                <p className="mt-0.5 text-[11px] text-muted-foreground">
                  Persistent setting for every project.
                </p>
              </div>
              {canManage ? (
                <Switch
                  checked={state.global_enabled}
                  disabled={!state.environment_enabled || update.isPending}
                  onCheckedChange={(checked) => setTargetEnabled(checked)}
                  aria-label="Toggle global code fixes"
                />
              ) : (
                <Badge variant={state.global_enabled ? "success" : "warning"}>
                  {state.global_enabled ? "Enabled" : "Paused"}
                </Badge>
              )}
            </div>

            <div className="flex items-center justify-between gap-4 p-3">
              <div>
                <p className="text-xs font-medium">Analysis-only mode</p>
                <p className="mt-0.5 text-[11px] text-muted-foreground">
                  Patches may be generated but no PRs are opened.
                </p>
              </div>
              <Badge variant={state.analysis_only ? "warning" : "outline"}>
                {state.analysis_only ? "On" : "Off"}
              </Badge>
            </div>
          </div>

          {!state.environment_enabled ? (
            <p className="rounded-lg border border-warning/20 bg-warning/10 px-3 py-2 text-[11px] text-warning">
              The environment master switch is off. Update CODE_FIX_ENABLED and
              restart the API before enabling the global switch.
            </p>
          ) : null}

          {state.environment_enabled && !state.global_effective ? (
            <p className="rounded-lg border border-warning/20 bg-warning/10 px-3 py-2 text-[11px] text-warning">
              New incidents will be stored analysis-only. No patches or Draft PRs
              will be created.
            </p>
          ) : null}

          {state.analysis_only ? (
            <p className="rounded-lg border border-warning/20 bg-warning/10 px-3 py-2 text-[11px] text-warning">
              Analysis-only mode is active. Clear CODE_FIX_ANALYSIS_ONLY to allow
              Draft PR creation.
            </p>
          ) : null}
        </CardContent>
      </Card>

      {canManage ? (
        <KillSwitchDialog
          open={targetEnabled !== null}
          onOpenChange={(open) => {
            if (!open) setTargetEnabled(null);
          }}
          title={
            enabling
              ? "Enable automated code fixes?"
              : "Pause automated code fixes?"
          }
          description={
            enabling
              ? "OpsFlow will resume generating patches and Draft PRs for every enabled project."
              : "Alert ingestion continues, but new incidents will be stored analysis-only until code fixes are enabled again."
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
