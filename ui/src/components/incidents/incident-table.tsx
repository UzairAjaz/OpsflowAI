import { AlertTriangle, ExternalLink } from "lucide-react";
import type { ReactNode } from "react";
import { useNavigate } from "react-router-dom";

import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
import {
  FixStatusBadge,
  OccurrencesBadge,
  SeverityBadge,
  StatusBadge,
} from "@/components/incidents/badges";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { formatDateTime, formatRelative } from "@/lib/format";
import type { IncidentSummary } from "@/types/api";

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
  emptyAction?: ReactNode;
  onClearFilters: () => void;
};

function locationLabel(incident: IncidentSummary): string {
  if (!incident.file_path) return "—";
  return incident.line_number
    ? `${incident.file_path}:${incident.line_number}`
    : incident.file_path;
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
  emptyAction,
  onClearFilters,
}: IncidentTableProps) {
  const navigate = useNavigate();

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
      <Card className="space-y-3 p-5">
        {Array.from({ length: 6 }).map((_, index) => (
          <Skeleton key={index} className="h-10 w-full" />
        ))}
      </Card>
    );
  }

  if (items.length === 0) {
    return (
      <Card className="p-5">
        <EmptyState
          icon={AlertTriangle}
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

  return (
    <Card className="overflow-hidden">
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead className="w-[100px]">Severity</TableHead>
            <TableHead className="w-[150px]">Project</TableHead>
            <TableHead>Error</TableHead>
            <TableHead className="w-[190px]">Location</TableHead>
            <TableHead className="w-[100px]">Occurrences</TableHead>
            <TableHead className="w-[140px]">Status</TableHead>
            <TableHead className="w-[130px]">Fix / CI</TableHead>
            <TableHead className="w-[70px]">PR</TableHead>
            <TableHead className="w-[95px]">Age</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {items.map((incident) => (
            <TableRow
              key={incident.thread_id}
              className="cursor-pointer"
              tabIndex={0}
              onClick={() => navigate(`/incidents/${incident.thread_id}`)}
              onKeyDown={(event) => {
                if (event.key === "Enter" || event.key === " ") {
                  event.preventDefault();
                  navigate(`/incidents/${incident.thread_id}`);
                }
              }}
            >
              <TableCell>
                <SeverityBadge severity={incident.severity} />
              </TableCell>
              <TableCell>
                <div className="text-xs font-medium">{incident.service}</div>
                <div className="mt-0.5 text-[11px] text-muted-foreground">
                  {incident.tenant_id}
                </div>
              </TableCell>
              <TableCell>
                <div className="max-w-[320px]">
                  <p className="truncate text-xs font-medium">
                    {incident.error_class || "Unknown error"}
                  </p>
                  <p className="truncate text-[11px] text-muted-foreground">
                    {incident.error_message || "No message recorded"}
                  </p>
                </div>
              </TableCell>
              <TableCell>
                <span
                  className="block max-w-[190px] truncate font-mono text-[11px] text-muted-foreground"
                  title={locationLabel(incident)}
                >
                  {locationLabel(incident)}
                </span>
              </TableCell>
              <TableCell>
                <OccurrencesBadge count={incident.occurrences} />
              </TableCell>
              <TableCell>
                <div className="flex flex-col items-start gap-1">
                  <StatusBadge status={incident.status} />
                  {incident.analysis_only && incident.status !== "analysis_only" ? (
                    <Badge variant="outline">Analysis only</Badge>
                  ) : null}
                </div>
              </TableCell>
              <TableCell>
                <FixStatusBadge
                  status={incident.fix_status}
                  ciStatus={incident.ci_status}
                />
              </TableCell>
              <TableCell>
                {incident.pr_url && incident.pr_number ? (
                  <a
                    href={incident.pr_url}
                    target="_blank"
                    rel="noreferrer"
                    onClick={(event) => event.stopPropagation()}
                    className="inline-flex items-center gap-1 text-xs hover:underline"
                  >
                    #{incident.pr_number}
                    <ExternalLink className="h-3 w-3 text-muted-foreground" />
                  </a>
                ) : (
                  <span className="text-[11px] text-muted-foreground">—</span>
                )}
              </TableCell>
              <TableCell>
                <span
                  className="text-[11px] text-muted-foreground"
                  title={formatDateTime(incident.created_at)}
                >
                  {formatRelative(incident.created_at)}
                </span>
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
      <div className="flex items-center justify-between border-t px-4 py-3">
        <p className="text-[11px] text-muted-foreground">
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
    </Card>
  );
}
