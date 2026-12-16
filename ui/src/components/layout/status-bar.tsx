import { Activity, Boxes, Clock3, Radio } from "lucide-react";

import { StatusDot, statusLabels } from "@/components/status-dot";
import { useHealth } from "@/hooks/use-health";
import { formatRelative } from "@/lib/format";
import { cn } from "@/lib/utils";

function overallStatus(statuses: string[]): string {
  if (!statuses.length) return "unknown";
  if (statuses.includes("down")) return "down";
  if (statuses.includes("degraded") || statuses.includes("unknown")) {
    return "degraded";
  }
  return "ok";
}

export function StatusBar() {
  const health = useHealth();
  const integrations = health.data?.integrations ?? [];
  const overall = overallStatus(integrations.map((item) => item.status));
  const sqs = integrations.find((item) => item.name === "SQS");

  return (
    <footer className="mt-auto hidden shrink-0 items-center justify-between border-t border-border/60 bg-background/60 px-4 py-1.5 text-[10px] text-muted-foreground backdrop-blur lg:flex lg:px-8">
      <div className="flex items-center gap-4">
        <span className="inline-flex items-center gap-1.5">
          <Activity className="h-3 w-3" />
          Local control plane
        </span>
        <span className="inline-flex items-center gap-1.5">
          <Boxes className="h-3 w-3" />
          OpsFlow v0.1.0
        </span>
      </div>

      <div className="flex items-center gap-4">
        {sqs ? (
          <span className="inline-flex items-center gap-1.5 font-mono">
            <Radio className="h-3 w-3" />
            SQS {sqs.detail}
          </span>
        ) : null}
        <span className="inline-flex items-center gap-1.5">
          <Clock3 className="h-3 w-3" />
          {health.data?.checked_at
            ? `checked ${formatRelative(health.data.checked_at)}`
            : "health pending"}
        </span>
        <span className="inline-flex items-center gap-1.5">
          <StatusDot status={overall} />
          <span
            className={cn(
              overall === "ok" && "text-success",
              overall === "degraded" && "text-warning",
              overall === "down" && "text-critical",
            )}
          >
            {statusLabels[overall]}
          </span>
        </span>
      </div>
    </footer>
  );
}
