import { ErrorState } from "@/components/error-state";
import { Card } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { StatusDot, statusLabels } from "@/components/status-dot";
import { useHealth } from "@/hooks/use-health";
import { formatLatency } from "@/lib/format";
import { cn } from "@/lib/utils";

export function HealthStrip() {
  const health = useHealth();
  const integrations = health.data?.integrations ?? [];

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
      <div className="grid grid-cols-2 divide-x divide-y sm:grid-cols-4 sm:divide-y-0">
        {health.isLoading
          ? Array.from({ length: 4 }).map((_, index) => (
              <div key={index} className="p-4">
                <Skeleton className="h-4 w-24" />
                <Skeleton className="mt-2 h-3 w-16" />
              </div>
            ))
          : integrations.map((integration) => (
              <div
                key={integration.name}
                className="min-w-0 p-4"
                title={integration.detail}
              >
                <div className="flex items-center justify-between gap-2">
                  <p className="truncate text-xs font-medium">{integration.name}</p>
                  <StatusDot status={integration.status} />
                </div>
                <div className="mt-1.5 flex items-baseline justify-between gap-2">
                  <p
                    className={cn(
                      "text-[11px] text-muted-foreground",
                      integration.status === "down" && "text-red-600",
                      integration.status === "degraded" && "text-amber-600",
                    )}
                  >
                    {statusLabels[integration.status] ?? "Unknown"}
                  </p>
                  <p className="text-[11px] tabular-nums text-muted-foreground">
                    {formatLatency(integration.latency_ms)}
                  </p>
                </div>
              </div>
            ))}
      </div>
    </Card>
  );
}
