import { BrainCircuit, Loader2 } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Switch } from "@/components/ui/switch";
import {
  useMemoryStatus,
  useUpdateMemorySwitch,
} from "@/hooks/use-memory";
import { errorMessage, notifyError, notifySuccess } from "@/lib/toast";

export function MemorySwitchCard({ canManage }: { canManage: boolean }) {
  const status = useMemoryStatus();
  const update = useUpdateMemorySwitch();
  const data = status.data;

  async function handleToggle(enabled: boolean) {
    try {
      await update.mutateAsync({ enabled, reason: "settings ui" });
      notifySuccess(
        enabled
          ? "Institutional memory enabled."
          : "Institutional memory paused.",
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
            <BrainCircuit className="h-3.5 w-3.5 text-muted-foreground" />
            Institutional memory
          </CardTitle>
          <p className="mt-1 text-[11px] leading-5 text-muted-foreground">
            Tenant-scoped memory of incidents, fixes, verification outcomes,
            and health findings that improves retrieval for future suggestions.
            Independent from code-fix and health switches.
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
            aria-label="Toggle institutional memory"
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
            <Badge variant={data.enabled ? "success" : "outline"}>
              effective {data.enabled ? "on" : "off"}
            </Badge>
            <Badge variant={data.shadow_mode ? "info" : "ai"}>
              {data.shadow_mode ? "shadow mode" : "prompt injection on"}
            </Badge>
            <Badge variant="outline">
              embeddings · {data.embedding_backend} ({data.embedding_model})
            </Badge>
            <Badge variant={data.postmortem_use_llm ? "ai" : "outline"}>
              postmortem llm {data.postmortem_use_llm ? "on" : "off"}
            </Badge>
          </>
        ) : (
          <p className="text-[11px] text-muted-foreground">Loading status…</p>
        )}
        {!data?.environment_enabled ? (
          <p className="w-full text-[11px] leading-5 text-muted-foreground">
            Set <code className="font-mono">MEMORY_ENABLED=true</code> in the
            deployment environment to enable institutional memory.
          </p>
        ) : null}
        {data?.shadow_mode && data?.environment_enabled ? (
          <p className="w-full text-[11px] leading-5 text-muted-foreground">
            Shadow mode records retrievals and citations without injecting them
            into prompts. Set <code className="font-mono">MEMORY_SHADOW_MODE=false</code>{" "}
            when ready to enable prompt injection.
          </p>
        ) : null}
      </CardContent>
    </Card>
  );
}
