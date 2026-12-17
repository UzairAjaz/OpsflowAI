import {
  ChevronLeft,
  ChevronRight,
  FolderGit2,
  Search,
  ScrollText,
  ShieldCheck,
  X,
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";

import { ErrorState } from "@/components/error-state";
import { PageHeader } from "@/components/page-header";
import { humanize } from "@/components/incidents/badges";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { TableSkeleton } from "@/components/ui/skeletons";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { useProjects } from "@/hooks/use-projects";
import { useAuditEvents } from "@/hooks/use-team";
import { auditSummary } from "@/lib/audit-summary";
import { formatDateTime, formatRelative } from "@/lib/format";

const PAGE_SIZE = 20;
const FETCH_SIZE = PAGE_SIZE + 1;

// Keep the picker useful even when the current page happens not to contain a
// particular event type. The backend remains the source of truth for filtering.
const knownActions = [
  "approval.approve",
  "approval.reject",
  "code_alert.received",
  "code_fix.ci_passed",
  "code_fix.patch_invalid",
  "code_fix.pr_opened",
  "code_fix.retry_requested",
  "code_fix.tests_failed",
  "incident.acknowledged",
  "project.created",
  "project.credentials_deleted",
  "project.credentials_saved",
  "project.deleted",
  "project.kill_switch_updated",
  "project.updated",
  "revert.pr_opened",
  "rulebook.create",
  "rulebook.delete",
  "rulebook.update",
  "settings.kill_switch_updated",
  "team.invited",
  "team.invitation_revoked",
  "team.member_removed",
  "team.role_updated",
  "verification.requested",
  "verification.resolved",
  "verification.resumed",
  "verification.started",
  "workspace.created",
  "workspace.deleted",
];

export function AuditPage() {
  const [search, setSearch] = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");
  const [action, setAction] = useState("");
  const [projectId, setProjectId] = useState("");
  const [offset, setOffset] = useState(0);
  const projects = useProjects();

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebouncedSearch(search.trim());
      setOffset(0);
    }, 250);
    return () => window.clearTimeout(timer);
  }, [search]);

  const audit = useAuditEvents(
    FETCH_SIZE,
    offset,
    debouncedSearch,
    action,
    projectId,
  );
  const pageRows = (audit.data ?? []).slice(0, PAGE_SIZE);
  const hasNext = (audit.data ?? []).length > PAGE_SIZE;
  const filtersActive = Boolean(debouncedSearch || action || projectId);
  const pageNumber = Math.floor(offset / PAGE_SIZE) + 1;
  const showingStart = pageRows.length ? offset + 1 : 0;
  const showingEnd = offset + pageRows.length;

  const actionOptions = useMemo(
    () =>
      Array.from(
        new Set([...knownActions, ...(audit.data ?? []).map((row) => row.action)]),
      ).sort(),
    [audit.data],
  );

  const projectOptions = useMemo(
    () =>
      [...(projects.data ?? [])].sort((a, b) =>
        a.service.localeCompare(b.service),
      ),
    [projects.data],
  );

  function clearFilters() {
    setSearch("");
    setDebouncedSearch("");
    setAction("");
    setProjectId("");
    setOffset(0);
  }

  return (
    <div className="space-y-5">
      <PageHeader
        eyebrow="Evidence trail"
        title="Audit log"
        description="Tenant-scoped record of ingestion, routing, remediation, approvals, verification, team, and security actions."
        actions={
          <Badge variant="outline">
            <ShieldCheck className="h-3 w-3" />
            Newest first
          </Badge>
        }
      />

      <Card className="p-3">
        <div className="flex flex-col gap-2 lg:flex-row lg:items-center">
          <div className="relative min-w-0 flex-1">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted-foreground" />
            <Input
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              placeholder="Search actor, action, or details…"
              aria-label="Search audit events"
              className="h-9 pl-9 pr-8 text-[11px]"
            />
            {search ? (
              <button
                type="button"
                onClick={() => setSearch("")}
                className="absolute right-2 top-1/2 -translate-y-1/2 rounded p-0.5 text-muted-foreground hover:text-foreground"
                aria-label="Clear audit search"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            ) : null}
          </div>

          <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
            <Select
              value={projectId}
              onChange={(event) => {
                setProjectId(event.target.value);
                setOffset(0);
              }}
              aria-label="Filter by project"
              className="h-9 min-w-[170px] text-[11px]"
            >
              <option value="">All projects</option>
              {projectOptions.map((project) => (
                <option key={project.mapping_id} value={project.mapping_id}>
                  {project.service}
                </option>
              ))}
            </Select>
            <Select
              value={action}
              onChange={(event) => {
                setAction(event.target.value);
                setOffset(0);
              }}
              aria-label="Filter by action type"
              className="h-9 min-w-[190px] text-[11px]"
            >
              <option value="">All actions</option>
              {actionOptions.map((value) => (
                <option key={value} value={value}>
                  {humanize(value)}
                </option>
              ))}
            </Select>
            {filtersActive ? (
              <Button
                type="button"
                variant="ghost"
                size="sm"
                onClick={clearFilters}
              >
                Clear filters
              </Button>
            ) : null}
          </div>
        </div>
      </Card>

      {audit.isError ? (
        <Card className="p-5">
          <ErrorState
            title="Audit log unavailable"
            message={
              audit.error instanceof Error
                ? audit.error.message
                : "Could not load audit events."
            }
            onRetry={() => audit.refetch()}
          />
        </Card>
      ) : (
        <Card className="overflow-hidden">
          {audit.isLoading ? (
            <TableSkeleton rows={6} columns={5} />
          ) : pageRows.length === 0 ? (
            <div className="flex flex-col items-center px-6 py-16 text-center">
              <ScrollText className="h-6 w-6 text-muted-foreground" />
              <p className="mt-3 text-sm font-medium">
                {filtersActive
                  ? "No audit events match these filters"
                  : "No audit events yet"}
              </p>
              <p className="mt-1 max-w-sm text-[11px] leading-5 text-muted-foreground">
                {filtersActive
                  ? "Adjust the search, project, or action filter to see more evidence."
                  : "Team, project, incident, and verification actions will appear here."}
              </p>
              {filtersActive ? (
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  className="mt-4"
                  onClick={clearFilters}
                >
                  Clear filters
                </Button>
              ) : null}
            </div>
          ) : (
            <Table className="min-w-[980px]">
              <TableHeader>
                <TableRow>
                  <TableHead className="w-[170px]">Action</TableHead>
                  <TableHead className="w-[150px]">Actor</TableHead>
                  <TableHead className="w-[160px]">Project</TableHead>
                  <TableHead>Details</TableHead>
                  <TableHead className="w-[150px]">When</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {pageRows.map((event) => {
                  const summary = auditSummary(
                    event.action,
                    event.details,
                    event.project_name,
                  );
                  return (
                    <TableRow key={event.log_id}>
                      <TableCell>
                        <Badge variant="outline">{humanize(event.action)}</Badge>
                      </TableCell>
                      <TableCell>
                        <p className="truncate text-[11px] font-medium">
                          {event.actor}
                        </p>
                        {event.ip ? (
                          <p className="mt-0.5 font-mono text-[9px] text-muted-foreground">
                            {event.ip}
                          </p>
                        ) : null}
                      </TableCell>
                      <TableCell>
                        {event.project_name ? (
                          <span
                            className="inline-flex max-w-[150px] items-center gap-1.5 rounded-md border border-primary/15 bg-primary/[0.06] px-2 py-1 text-[10px] font-medium text-foreground"
                            title={event.project_name}
                          >
                            <FolderGit2 className="h-3 w-3 shrink-0 text-primary" />
                            <span className="truncate">{event.project_name}</span>
                          </span>
                        ) : (
                          <span className="text-[10px] text-muted-foreground/70">
                            Workspace
                          </span>
                        )}
                      </TableCell>
                      <TableCell>
                        {summary ? (
                          <p
                            className="max-w-[420px] truncate text-[11px] text-muted-foreground"
                            title={summary}
                          >
                            {summary}
                          </p>
                        ) : (
                          <span className="text-[10px] text-muted-foreground/50">
                            —
                          </span>
                        )}
                        {event.incident_id ? (
                          <p className="mt-0.5 font-mono text-[9px] text-muted-foreground/50">
                            incident {event.incident_id}
                          </p>
                        ) : null}
                      </TableCell>
                      <TableCell>
                        <p
                          className="text-[10px] text-muted-foreground"
                          title={formatDateTime(event.created_at)}
                        >
                          {formatRelative(event.created_at)}
                        </p>
                      </TableCell>
                    </TableRow>
                  );
                })}
              </TableBody>
            </Table>
          )}

          <div className="flex flex-col gap-2 border-t border-border/60 px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
            <p className="text-[10px] text-muted-foreground">
              {pageRows.length
                ? `Showing ${showingStart}–${showingEnd}${hasNext ? "+" : ""} events`
                : "No events on this page"}
            </p>
            <div className="flex items-center gap-2">
              <span className="mr-1 text-[10px] tabular-nums text-muted-foreground">
                Page {pageNumber}
              </span>
              <Button
                variant="outline"
                size="sm"
                disabled={offset === 0 || audit.isFetching}
                onClick={() =>
                  setOffset((value) => Math.max(0, value - PAGE_SIZE))
                }
              >
                <ChevronLeft className="h-3 w-3" />
                Previous
              </Button>
              <Button
                variant="outline"
                size="sm"
                disabled={!hasNext || audit.isFetching}
                onClick={() => setOffset((value) => value + PAGE_SIZE)}
              >
                Next
                <ChevronRight className="h-3 w-3" />
              </Button>
            </div>
          </div>
        </Card>
      )}
    </div>
  );
}
