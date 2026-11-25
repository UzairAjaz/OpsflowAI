import { useIsFetching, useQueryClient } from "@tanstack/react-query";
import { RefreshCw } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { StatusDot, statusLabels } from "@/components/status-dot";
import { useHealth } from "@/hooks/use-health";
import { usePrincipal } from "@/hooks/use-principal";
import { cn } from "@/lib/utils";

function overallStatus(statuses: string[]) {
  if (!statuses.length) return "unknown";
  if (statuses.includes("down")) return "down";
  if (statuses.includes("degraded") || statuses.includes("unknown")) {
    return "degraded";
  }
  return "ok";
}

export function Topbar({ title }: { title: string }) {
  const queryClient = useQueryClient();
  const isFetching = useIsFetching();
  const health = useHealth();
  const principal = usePrincipal();
  const statuses = health.data?.integrations.map((item) => item.status) ?? [];
  const overall = overallStatus(statuses);

  return (
    <header className="sticky top-0 z-30 flex h-14 shrink-0 items-center justify-between border-b bg-background/95 px-4 backdrop-blur sm:px-6 lg:px-8">
      <div className="flex items-center gap-2 text-sm">
        <span className="hidden text-muted-foreground sm:inline">OpsFlow</span>
        <span className="hidden text-muted-foreground/50 sm:inline">/</span>
        <span className="font-medium">{title}</span>
      </div>

      <div className="flex items-center gap-3">
        <div
          className="hidden items-center gap-1.5 text-[11px] text-muted-foreground sm:flex"
          title={
            health.data
              ? health.data.integrations
                  .map((item) => `${item.name}: ${item.detail}`)
                  .join("\n")
              : "Checking integrations"
          }
        >
          <StatusDot status={overall} />
          <span>{health.isLoading ? "Checking" : statusLabels[overall]}</span>
        </div>

        <Badge variant="outline" className="hidden sm:inline-flex">
          Local
        </Badge>

        {principal.data ? (
          <span className="hidden text-[11px] text-muted-foreground md:inline">
            {principal.data.tenant_id} / {principal.data.role}
          </span>
        ) : null}

        <Button
          variant="ghost"
          size="icon"
          aria-label="Refresh data"
          title="Refresh data"
          onClick={() => queryClient.invalidateQueries()}
        >
          <RefreshCw className={cn("h-3.5 w-3.5", isFetching > 0 && "animate-spin")} />
        </Button>
      </div>
    </header>
  );
}
