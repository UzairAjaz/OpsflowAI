import {
  Bot,
  Database,
  Radio,
  Zap,
  type LucideIcon,
} from "lucide-react";

import { ErrorState } from "@/components/error-state";
import { Card } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { StatusDot, statusLabels } from "@/components/status-dot";
import { useHealth } from "@/hooks/use-health";
import { formatLatency, formatRelative } from "@/lib/format";
import { cn } from "@/lib/utils";

const overallCopy: Record<string, string> = {
  ok: "All systems operational",
  degraded: "Degraded — core services are running",
  unknown: "Status unknown",
};

function issueLabel(status: string): string {
  return status === "down" ? "Unreachable" : statusLabels[status] ?? "Unknown";
}

const iconByName: Record<string, LucideIcon> = {
  Postgres: Database,
  Redis: Zap,
  SQS: Radio,
  Ollama: Bot,
};

function overallStatus(statuses: string[]): string {
  if (!statuses.length) return "unknown";
  if (
    statuses.includes("down") ||
    statuses.includes("degraded") ||
    statuses.includes("unknown")
  ) {
    return "degraded";
  }
  return "ok";
}

export function HealthStrip() {
  const health = useHealth();
  const integrations = health.data?.integrations ?? [];
  const overall =
    health.isError && !health.data
      ? "degraded"
      : overallStatus(integrations.map((item) => item.status));
  const attention = integrations.filter((item) => item.status !== "ok");

  if (health.isError && !health.data) {
    return (
      <Card className="p-5">
        <ErrorState
          title="Health checks unavailable"
          message={
            health.error instanceof Error
              ? health.error.message
              : "Could not reach the health endpoint."
          }
          onRetry={() => health.refetch()}
        />
      </Card>
    );
  }

  return (
    <Card className="overflow-hidden">
      <div className="flex flex-col gap-2 border-b border-border/60 bg-surface/35 px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex items-center gap-2">
          <StatusDot status={overall} />
          <p
            className={cn(
              "text-xs font-medium",
              overall === "ok" && "text-success",
              overall === "degraded" && "text-warning",
            )}
          >
            {health.isLoading ? "Checking integrations…" : overallCopy[overall]}
          </p>
          {!health.isLoading ? (
            <span className="text-[10px] text-muted-foreground">
              ·{" "}
              {attention.length > 0
                ? `${attention.length} need attention`
                : `${integrations.length} integrations`}
            </span>
          ) : null}
        </div>
        <p className="text-[10px] tabular-nums text-muted-foreground">
          {health.data?.checked_at
            ? `Checked ${formatRelative(health.data.checked_at)}`
            : "Refreshes every 30 seconds"}
        </p>
      </div>

      {health.isLoading ? (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4">
          {Array.from({ length: 4 }).map((_, index) => (
            <div
              key={index}
              className={cn(
                "p-4",
                index > 0 && "border-t border-border/50 sm:border-l sm:border-t-0",
                index >= 2 && "sm:border-t lg:border-t-0",
              )}
            >
              <Skeleton className="h-3 w-20" />
              <Skeleton className="mt-3 h-2.5 w-28" />
            </div>
          ))}
        </div>
      ) : integrations.length === 0 ? (
        <p className="px-4 py-6 text-center text-xs text-muted-foreground">
          No integration checks reported.
        </p>
      ) : (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4">
          {integrations.map((integration, index) => {
            const Icon = iconByName[integration.name] ?? Radio;
            return (
              <div
                key={integration.name}
                className={cn(
                  "min-w-0 p-4 transition-colors duration-150 hover:bg-accent/25",
                  index > 0 &&
                    "border-t border-border/50 sm:border-l sm:border-t-0",
                  index >= 2 && "sm:border-t lg:border-t-0",
                )}
                title={integration.detail}
              >
                <div className="flex items-center justify-between gap-2">
                  <div className="flex min-w-0 items-center gap-2">
                    <Icon
                      className={cn(
                        "h-3.5 w-3.5 shrink-0 text-muted-foreground",
                        integration.name === "Ollama" &&
                          "text-ai drop-shadow-[0_0_8px_hsl(var(--primary)/0.35)]",
                      )}
                    />
                    <p className="truncate text-xs font-medium">
                      {integration.name}
                    </p>
                  </div>
                  <StatusDot status={integration.status} />
                </div>
                <div className="mt-2.5 flex items-baseline justify-between gap-2">
                  <p
                    className={cn(
                      "truncate text-[10px] text-muted-foreground",
                      integration.status === "down" && "text-critical",
                      integration.status === "degraded" && "text-warning",
                    )}
                    title={integration.detail}
                  >
                    {issueLabel(integration.status)} · {integration.detail}
                  </p>
                  <p className="shrink-0 font-mono text-[10px] tabular-nums text-muted-foreground">
                    {formatLatency(integration.latency_ms)}
                  </p>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </Card>
  );
}
