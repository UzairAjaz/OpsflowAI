import { ArrowRight, GitBranch, Route } from "lucide-react";

import { RoutingSourceBadge } from "@/components/incidents/badges";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import type { IncidentDetail } from "@/types/api";

function sourceHint(source: string | null): string {
  switch (source) {
    case "exact_match":
      return "An exact CloudWatch log group route selected this branch.";
    case "environment_match":
      return "No exact log group route matched; the environment was unambiguous.";
    case "fallback":
      return "No route matched. The project fallback policy selected this branch.";
    case "unmapped":
      return "No route matched. The incident is held for manual routing or analysis only.";
    default:
      return "Routing metadata was not recorded for this incident.";
  }
}

function emptyRouteCopy(source: string | null): string {
  if (source === "fallback") {
    return "No specific route; the project fallback policy was used.";
  }
  if (source === "unmapped") {
    return "No route matched this log group.";
  }
  if (source) {
    return "The matched route is no longer available.";
  }
  return "No route information was captured.";
}

export function IncidentRouting({ incident }: { incident: IncidentDetail }) {
  const legacySnapshotMissing =
    !incident.resolved_target_branch && !incident.routing_source;
  const branch =
    incident.resolved_target_branch ??
    (legacySnapshotMissing ? incident.project?.target_branch ?? null : null);
  const route = incident.routing_route;
  const source = incident.routing_source;
  const snapshotMissing =
    legacySnapshotMissing && Boolean(incident.project?.target_branch);

  return (
    <Card>
      <CardHeader className="flex-row items-center justify-between space-y-0">
        <CardTitle className="flex items-center gap-2">
          <Route className="h-3.5 w-3.5 text-muted-foreground" />
          Routing decision
        </CardTitle>
        <RoutingSourceBadge source={source} />
      </CardHeader>
      <CardContent>
        <div className="rounded-xl border border-border/60 bg-surface/30 p-3">
          <div className="flex items-center justify-between gap-3">
            <span className="mono-label">Target branch</span>
            {branch ? (
              <span className="inline-flex items-center gap-1 rounded-md border border-border/60 bg-card px-2 py-1 font-mono text-[10px]">
                <GitBranch className="h-3 w-3 text-primary" />
                {branch}
              </span>
            ) : (
              <span className="text-[11px] text-muted-foreground">Not resolved</span>
            )}
          </div>

          <div className="mt-3 border-t border-border/50 pt-3">
            <p className="mono-label">Matched route</p>
            {route ? (
              <div className="mt-2">
                <p className="break-all font-mono text-[10px] leading-4 text-foreground/85">
                  {route.source_log_group}
                </p>
                <div className="mt-2 flex flex-wrap items-center gap-1.5 text-[10px] text-muted-foreground">
                  {route.environment ? (
                    <Badge variant="outline">{route.environment}</Badge>
                  ) : (
                    <span>No environment</span>
                  )}
                  <ArrowRight className="h-3 w-3 text-muted-foreground/50" />
                  <span className="rounded border border-border/60 bg-card px-1.5 py-0.5 font-mono text-[10px] text-foreground/85">
                    {route.target_branch}
                  </span>
                </div>
              </div>
            ) : (
              <p className="mt-2 text-[10px] leading-4 text-muted-foreground">
                {emptyRouteCopy(source)}
              </p>
            )}
          </div>
        </div>

        <p className="mt-3 text-[10px] leading-4 text-muted-foreground">
          {sourceHint(source)}
        </p>

        {snapshotMissing ? (
          <p className="mt-2 rounded-lg border border-warning/20 bg-warning/10 px-2 py-1.5 text-[10px] leading-4 text-warning">
            Snapshot missing; showing the project default branch.
          </p>
        ) : null}
      </CardContent>
    </Card>
  );
}
