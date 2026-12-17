import {
  AlertTriangle,
  ChevronRight,
  ExternalLink,
  GitPullRequest,
  type LucideIcon,
} from "lucide-react";
import type { ReactNode } from "react";

import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
import {
  FixStatusBadge,
  OccurrencesBadge,
  SeverityBadge,
  StatusBadge,
} from "@/components/incidents/badges";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { TableSkeleton } from "@/components/ui/skeletons";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { formatDateTime, formatRelative } from "@/lib/format";
import { cn } from "@/lib/utils";
import type { IncidentSummary } from "@/types/api";

const stages = ["ingested", "analyzed", "patch", "pr", "merged", "verified"];

type IncidentTableProps = {
  items: IncidentSummary[];
  total: number;
  loading: boolean;
  error: Error | null;
  onRetry: () => void;
  hasNextPage: boolean;
  isFetchingNextPage: boolean;
  onLoadMore: () => void;
  isFiltered: boolean;
  emptyTitle: string;
  emptyDescription: string;
  emptyIcon?: LucideIcon;
  emptyTone?: "neutral" | "positive" | "warning";
  emptyAction?: ReactNode;
  onClearFilters: () => void;
  onSelect: (incident: IncidentSummary) => void;
  selectedId?: string | null;
};

function locationLabel(incident: IncidentSummary): string {
  if (!incident.file_path) return "—";
  return incident.line_number
    ? `${incident.file_path}:${incident.line_number}`
    : incident.file_path;
}

function StageRail({ incident }: { incident: IncidentSummary }) {
  const foundIndex = stages.indexOf(incident.stage);
  const current = incident.status === "rejected" ? 0 : Math.max(0, foundIndex);
  return (
    <div
      className="flex items-center gap-1"
      title={`Stage: ${incident.stage}`}
      aria-label={`Pipeline stage ${incident.stage}`}
    >
      {stages.map((stage, index) => (
        <span
          key={stage}
          className={cn(
            "h-1.5 rounded-full transition-colors",
            index < current
              ? "w-3 bg-success/70"
              : index === current
                ? "w-4 bg-primary"
                : "w-2.5 bg-border",
          )}
        />
      ))}
    </div>
  );
}

export function IncidentTable({
  items,
  total,
  loading,
  error,
  onRetry,
  hasNextPage,
  isFetchingNextPage,
  onLoadMore,
  isFiltered,
  emptyTitle,
  emptyDescription,
  emptyIcon = AlertTriangle,
  emptyTone = "neutral",
  emptyAction,
  onClearFilters,
  onSelect,
  selectedId,
}: IncidentTableProps) {
  if (error) {
    return (
      <Card className="p-5">
        <ErrorState
          title="Incidents unavailable"
          message={error.message}
          onRetry={onRetry}
        />
      </Card>
    );
  }

  if (loading) {
    return (
      <Card className="overflow-hidden">
        <TableSkeleton rows={7} columns={9} />
      </Card>
    );
  }

  if (items.length === 0) {
    return (
      <Card className="p-5">
        <EmptyState
          icon={emptyIcon}
          tone={emptyTone}
          title={emptyTitle}
          description={emptyDescription}
          action={
            isFiltered ? (
              <Button variant="outline" size="sm" onClick={onClearFilters}>
                Clear filters
              </Button>
            ) : (
              emptyAction
            )
          }
        />
      </Card>
    );
  }

  const footer = (
    <div className="flex items-center justify-between border-t border-border/60 px-4 py-3">
      <p className="text-[10px] text-muted-foreground">
        Showing {items.length} of {total} incidents
      </p>
      {hasNextPage ? (
        <Button
          variant="outline"
          size="sm"
          onClick={onLoadMore}
          disabled={isFetchingNextPage}
        >
          {isFetchingNextPage ? "Loading…" : "Load more"}
        </Button>
      ) : null}
    </div>
  );

  return (
    <Card className="overflow-hidden">
      <div className="hidden md:block">
        <Table className="min-w-[1040px]">
          <TableHeader>
            <TableRow>
              <TableHead className="w-[108px]">Severity</TableHead>
              <TableHead>Incident</TableHead>
              <TableHead className="w-[170px]">Project</TableHead>
              <TableHead className="w-[110px]">Stage</TableHead>
              <TableHead className="w-[90px]">Hits</TableHead>
              <TableHead className="w-[130px]">Status</TableHead>
              <TableHead className="w-[120px]">CI / Fix</TableHead>
              <TableHead className="w-[70px]">PR</TableHead>
              <TableHead className="w-[100px]">Age</TableHead>
              <TableHead className="w-8" />
            </TableRow>
          </TableHeader>
          <TableBody>
            {items.map((incident) => (
              <TableRow
                key={incident.incident_id}
                tabIndex={0}
                aria-label={`Preview ${incident.thread_id}`}
                onClick={() => onSelect(incident)}
                onKeyDown={(event) => {
                  if (event.key === "Enter" || event.key === " ") {
                    event.preventDefault();
                    onSelect(incident);
                  }
                }}
                className={cn(
                  "group cursor-pointer focus-visible:bg-accent/50 focus-visible:outline-none",
                  selectedId === incident.incident_id &&
                    "bg-accent/45 hover:bg-accent/45",
                )}
                data-state={
                  selectedId === incident.incident_id ? "selected" : undefined
                }
              >
                <TableCell>
                  <SeverityBadge severity={incident.severity} />
                </TableCell>
                <TableCell>
                  <div className="min-w-0">
                    <div className="flex items-center gap-2">
                      <p className="truncate text-[12px] font-medium">
                        {incident.error_class || "Unknown error"}
                      </p>
                      {incident.analysis_only ? (
                        <span className="shrink-0 rounded-full border border-border/70 px-1.5 py-0.5 text-[9px] text-muted-foreground">
                          analysis
                        </span>
                      ) : null}
                    </div>
                    <p className="mt-0.5 line-clamp-1 text-[10px] text-muted-foreground">
                      {incident.error_message || "No message recorded"}
                    </p>
                    <p className="mt-1 truncate font-mono text-[9px] text-muted-foreground/70">
                      {locationLabel(incident)}
                    </p>
                  </div>
                </TableCell>
                <TableCell>
                  <p className="truncate text-[11px] font-medium">
                    {incident.service}
                  </p>
                  <p className="mt-0.5 text-[10px] text-muted-foreground">
                    {incident.tenant_id}
                    {incident.environment ? ` · ${incident.environment}` : ""}
                  </p>
                </TableCell>
                <TableCell>
                  <StageRail incident={incident} />
                  <p className="mt-1 capitalize text-[9px] text-muted-foreground">
                    {incident.stage}
                  </p>
                </TableCell>
                <TableCell>
                  <OccurrencesBadge count={incident.occurrences} />
                </TableCell>
                <TableCell>
                  <StatusBadge status={incident.status} />
                </TableCell>
                <TableCell>
                  <FixStatusBadge
                    status={incident.fix_status}
                    ciStatus={incident.ci_status}
                  />
                </TableCell>
                <TableCell>
                  {incident.pr_url ? (
                    <a
                      href={incident.pr_url}
                      target="_blank"
                      rel="noreferrer"
                      onClick={(event) => event.stopPropagation()}
                      className="inline-flex items-center gap-1 text-[11px] text-primary hover:underline"
                      title={`Open PR #${incident.pr_number}`}
                    >
                      <GitPullRequest className="h-3.5 w-3.5" />
                      {incident.pr_number}
                      <ExternalLink className="h-2.5 w-2.5" />
                    </a>
                  ) : (
                    <span className="text-[11px] text-muted-foreground/40">—</span>
                  )}
                </TableCell>
                <TableCell>
                  <span
                    className="whitespace-nowrap text-[10px] text-muted-foreground"
                    title={formatDateTime(incident.last_seen ?? incident.created_at)}
                  >
                    {formatRelative(incident.last_seen ?? incident.created_at)}
                  </span>
                </TableCell>
                <TableCell>
                  <ChevronRight className="h-3.5 w-3.5 text-muted-foreground/30 transition-colors group-hover:text-foreground" />
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>

      <div className="divide-y divide-border/50 md:hidden">
        {items.map((incident) => (
          <button
            key={incident.incident_id}
            type="button"
            onClick={() => onSelect(incident)}
            className="w-full px-4 py-4 text-left transition-colors hover:bg-accent/30 focus-visible:bg-accent/40 focus-visible:outline-none"
          >
            <div className="flex items-start justify-between gap-3">
              <div className="flex min-w-0 items-center gap-2">
                <SeverityBadge severity={incident.severity} />
                <span className="truncate text-[11px] text-muted-foreground">
                  {incident.service}
                </span>
              </div>
              <span className="shrink-0 text-[10px] text-muted-foreground">
                {formatRelative(incident.last_seen ?? incident.created_at)}
              </span>
            </div>
            <p className="mt-2 truncate text-[13px] font-medium">
              {incident.error_class || "Unknown error"}
            </p>
            <p className="mt-0.5 line-clamp-2 text-[11px] leading-4 text-muted-foreground">
              {incident.error_message || "No message recorded"}
            </p>
            <div className="mt-3 flex flex-wrap items-center gap-2">
              <StatusBadge status={incident.status} />
              <FixStatusBadge
                status={incident.fix_status}
                ciStatus={incident.ci_status}
              />
              <StageRail incident={incident} />
              <span className="ml-auto text-[10px] text-muted-foreground">
                {incident.occurrences}×
              </span>
            </div>
          </button>
        ))}
      </div>

      {footer}
    </Card>
  );
}
