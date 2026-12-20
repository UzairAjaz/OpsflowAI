import { Activity, Loader2 } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Switch } from "@/components/ui/switch";
import {
  useHealthStatus,
  useUpdateHealthSwitch,
} from "@/hooks/use-repository-health";
import { errorMessage, notifyError, notifySuccess } from "@/lib/toast";

export function HealthAgentSwitchCard({ canManage }: { canManage: boolean }) {
  const status = useHealthStatus();
  const update = useUpdateHealthSwitch();
  const data = status.data;

  async function handleToggle(enabled: boolean) {
    try {
      await update.mutateAsync({ enabled, reason: "settings ui" });
      notifySuccess(
        enabled
          ? "Repository health agent enabled."
          : "Repository health agent paused.",
      );
    } catch (error) {
      notifyError(errorMessage(error));
    }
  }

  return (
    <Card>
      <CardHeader className="flex flex-row items-start justify-between gap-4 space-y-0">
        <div className="min-w-0">
          <CardTitle className="flex items-center gap-2">
            <Activity className="h-3.5 w-3.5 text-muted-foreground" />
            Repository health agent
          </CardTitle>
          <p className="mt-1 text-[11px] leading-5 text-muted-foreground">
            Proactive scans, LLM review, and allowlisted Draft PRs for this
            workspace. Separate from reactive code-fix kill switches.
          </p>
        </div>
        <div className="flex shrink-0 items-center gap-2">
          {update.isPending || status.isFetching ? (
            <Loader2 className="h-3.5 w-3.5 animate-spin text-muted-foreground" />
          ) : null}
          <Switch
            checked={Boolean(data?.global_enabled)}
            disabled={!canManage || !data || update.isPending}
            onCheckedChange={(checked) => void handleToggle(checked)}
            aria-label="Toggle repository health agent"
          />
        </div>
      </CardHeader>
      <CardContent className="flex flex-wrap items-center gap-2">
        {data ? (
          <>
            <Badge variant={data.environment_enabled ? "success" : "danger"}>
              environment {data.environment_enabled ? "on" : "off"}
            </Badge>
            <Badge variant={data.global_enabled ? "success" : "warning"}>
              workspace {data.global_enabled ? "on" : "paused"}
            </Badge>
            <Badge variant={data.global_effective ? "success" : "outline"}>
              effective {data.global_effective ? "on" : "off"}
            </Badge>
            <Badge variant={data.llm_enabled ? "ai" : "outline"}>
              llm {data.llm_enabled ? "enabled" : "off"}
            </Badge>
            {data.analysis_only ? (
              <Badge variant="info">analysis only</Badge>
            ) : null}
            {data.platform_kill_switch_active ? (
              <Badge variant="danger">platform paused</Badge>
            ) : null}
          </>
        ) : (
          <p className="text-[11px] text-muted-foreground">Loading status…</p>
        )}
        {!data?.environment_enabled ? (
          <p className="w-full text-[11px] leading-5 text-muted-foreground">
            Set <code className="font-mono">HEALTH_AGENT_ENABLED=true</code> in the
            deployment environment to enable proactive scans.
          </p>
        ) : null}
      </CardContent>
    </Card>
  );
}
