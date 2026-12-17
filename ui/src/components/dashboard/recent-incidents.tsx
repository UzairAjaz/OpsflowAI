import { ArrowUpRight, Inbox } from "lucide-react";
import { Link } from "react-router-dom";

import { EmptyState } from "@/components/empty-state";
import {
  SeverityBadge,
  StatusBadge,
} from "@/components/incidents/badges";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { useRecentIncidents } from "@/hooks/use-dashboard";
import { formatRelative } from "@/lib/format";

export function RecentIncidents() {
  const incidents = useRecentIncidents(6);
  const items = incidents.data?.items ?? [];

  return (
    <Card className="overflow-hidden">
      <CardHeader className="flex-row items-center justify-between space-y-0">
        <div>
          <CardTitle>Recent incidents</CardTitle>
          <p className="mt-1 text-[11px] text-muted-foreground">
            The latest signals moving through the pipeline
          </p>
        </div>
        <Link
          to="/incidents"
          className="inline-flex items-center gap-1 text-[11px] font-medium text-primary underline-offset-4 hover:underline"
        >
          View all
          <ArrowUpRight className="h-3 w-3" />
        </Link>
      </CardHeader>
      <CardContent className="p-0">
        {incidents.isLoading ? (
          <div className="space-y-2 px-5 pb-5">
            {Array.from({ length: 5 }).map((_, index) => (
              <Skeleton key={index} className="h-12 w-full" />
            ))}
          </div>
        ) : items.length === 0 ? (
          <div className="px-5 pb-5">
            <EmptyState
              icon={Inbox}
              title="No incidents yet"
              description="Alerts from CloudWatch will appear here as OpsFlow processes them."
            />
          </div>
        ) : (
          <div className="divide-y divide-border/50">
            {items.map((incident) => (
              <Link
                key={incident.incident_id}
                to={`/incidents/${incident.thread_id}`}
                className="group flex items-center gap-3 px-5 py-3 transition-colors hover:bg-accent/30"
              >
                <span className="flex w-[78px] shrink-0">
                  <SeverityBadge severity={incident.severity} />
                </span>
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-[12px] font-medium">
                    {incident.error_class || "Unknown error"}
                  </span>
                  <span className="mt-0.5 block truncate text-[10px] text-muted-foreground">
                    {incident.service}
                    {incident.file_path
                      ? ` · ${incident.file_path}${
                          incident.line_number ? `:${incident.line_number}` : ""
                        }`
                      : ""}
                  </span>
                </span>
                <span className="hidden w-[112px] shrink-0 sm:block">
                  <StatusBadge status={incident.status} />
                </span>
                <span className="w-[76px] shrink-0 text-right font-mono text-[10px] text-muted-foreground">
                  {formatRelative(incident.last_seen ?? incident.created_at)}
                </span>
                <ArrowUpRight className="h-3.5 w-3.5 shrink-0 text-muted-foreground/40 transition-colors group-hover:text-foreground" />
              </Link>
            ))}
          </div>
        )}
      </CardContent>
    </Card>
  );
}
