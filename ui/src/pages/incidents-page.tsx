import {
  CheckCircle2,
  FolderGit2,
  Plus,
  Search,
  SearchX,
  X,
} from "lucide-react";
import { useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { PageHeader } from "@/components/page-header";
import { IncidentPreview } from "@/components/incidents/incident-preview";
import { IncidentTable } from "@/components/incidents/incident-table";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { useDebouncedValue } from "@/hooks/use-debounced-value";
import { useIncidents } from "@/hooks/use-incidents";
import { usePrincipal } from "@/hooks/use-principal";
import { useProjects } from "@/hooks/use-projects";
import { canManageWorkspace } from "@/lib/permissions";
import { cn } from "@/lib/utils";
import type { IncidentSummary } from "@/types/api";

const views = [
  { id: "all", label: "All" },
  {
    id: "attention",
    label: "Needs attention",
    statuses: [
      "pending",
      "analysis_only",
      "ci_failed",
      "awaiting_approval",
      "awaiting_review",
      "verifying",
      "awaiting_routing",
      "missing_credentials",
      "inconclusive",
    ],
  },
  { id: "review", label: "Awaiting review", statuses: ["awaiting_review"] },
  { id: "verifying", label: "Verifying", statuses: ["verifying"] },
  {
    id: "closed",
    label: "Resolved",
    statuses: ["resolved", "resurfaced", "rejected"],
  },
] as const;

const statusOptions = [
  { value: "awaiting_routing", label: "Awaiting routing" },
  { value: "awaiting_approval", label: "Awaiting approval" },
  { value: "awaiting_review", label: "Awaiting review" },
  { value: "ci_failed", label: "CI failed" },
  { value: "verifying", label: "Verifying" },
  { value: "missing_credentials", label: "Missing credentials" },
  { value: "inconclusive", label: "Inconclusive" },
  { value: "merged", label: "Merged" },
  { value: "resolved", label: "Resolved" },
  { value: "resurfaced", label: "Resurfaced" },
  { value: "rejected", label: "Rejected" },
  { value: "analysis_only", label: "Analysis only" },
  { value: "pending", label: "Pending" },
];

const severityOptions = [
  { value: "critical", label: "Critical" },
  { value: "high", label: "High" },
  { value: "medium", label: "Medium" },
  { value: "low", label: "Low" },
  { value: "info", label: "Info" },
];

export function IncidentsPage() {
  const projects = useProjects();
  const principal = usePrincipal();
  const canManage = canManageWorkspace(principal.data?.role);
  const [searchParams, setSearchParams] = useSearchParams();
  const [selected, setSelected] = useState<IncidentSummary | null>(null);

  const view = searchParams.get("view") ?? "all";
  const project = searchParams.get("project") ?? "all";
  const status = searchParams.get("status") ?? "all";
  const severity = searchParams.get("severity") ?? "all";
  const q = searchParams.get("q") ?? "";
  const debouncedSearch = useDebouncedValue(q, 300);

  function updateParam(key: string, value: string) {
    const next = new URLSearchParams(searchParams);
    if (!value || value === "all" || (key === "view" && value === "all")) {
      next.delete(key);
    } else {
      next.set(key, value);
    }
    setSearchParams(next, { replace: true });
  }

  const filters = useMemo(() => {
    const [tenantId, service] =
      project === "all" ? [undefined, undefined] : project.split("::");
    const selectedView = views.find((item) => item.id === view);
    const statuses =
      status !== "all"
        ? [status]
        : selectedView && "statuses" in selectedView
          ? [...selectedView.statuses]
          : undefined;
    return {
      tenantId,
      service,
      statuses,
      severity: severity === "all" ? undefined : severity,
      search: debouncedSearch,
    };
  }, [project, status, severity, debouncedSearch, view]);

  const incidents = useIncidents(filters);
  const items = incidents.data?.pages.flatMap((page) => page.items) ?? [];
  const total = incidents.data?.pages[0]?.total ?? 0;
  const isFiltered =
    project !== "all" ||
    status !== "all" ||
    severity !== "all" ||
    q.trim().length > 0 ||
    view !== "all";
  const projectCount = projects.data?.length ?? 0;

  function clearFilters() {
    const next = new URLSearchParams();
    setSearchParams(next, { replace: true });
    setSelected(null);
  }

  const emptyTitle =
    projectCount === 0
      ? "No projects configured"
      : isFiltered
        ? "No incidents match these filters"
        : "No incidents yet. Your system is healthy.";
  const emptyDescription =
    projectCount === 0
      ? "Add a project profile so alerts can be linked to a repository."
      : isFiltered
        ? "Try clearing the search or widening the project, status, or severity filters."
        : "Alerts from CloudWatch will appear here as OpsFlow processes them.";
  const emptyIcon =
    projectCount === 0 ? FolderGit2 : isFiltered ? SearchX : CheckCircle2;
  const emptyTone: "neutral" | "positive" =
    projectCount > 0 && !isFiltered ? "positive" : "neutral";

  return (
    <div className="space-y-5">
      <PageHeader
        eyebrow="Incident inbox"
        title="Incidents"
        description="Every signal from ingestion through verification, with the next action clearly marked."
        actions={
          canManage ? (
            <Button asChild variant="outline" size="sm">
              <Link to="/projects?new=1">
                <Plus className="h-3.5 w-3.5" />
                Add project
              </Link>
            </Button>
          ) : undefined
        }
      />

      <Card className="overflow-hidden">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border/60 px-3 py-2.5">
          <div className="scrollbar-thin flex items-center gap-1 overflow-x-auto">
            {views.map((item) => (
              <button
                key={item.id}
                type="button"
                onClick={() => updateParam("view", item.id)}
                className={cn(
                  "whitespace-nowrap rounded-lg px-3 py-1.5 text-[11px] font-medium transition-colors",
                  view === item.id
                    ? "bg-primary/10 text-foreground shadow-[inset_0_0_0_1px_hsl(var(--primary)/0.2)]"
                    : "text-muted-foreground hover:bg-accent/40 hover:text-foreground",
                )}
              >
                {item.label}
              </button>
            ))}
          </div>
          <div className="flex items-center gap-2 text-[10px] text-muted-foreground">
            <span className="live-dot" />
            Live · {total} incident{total === 1 ? "" : "s"}
          </div>
        </div>

        <div className="flex flex-col gap-2 p-3 lg:flex-row lg:items-center">
          <div className="relative min-w-0 flex-1">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted-foreground" />
            <Input
              value={q}
              onChange={(event) => updateParam("q", event.target.value)}
              placeholder="Search error, file, thread, or PR…"
              className="pl-9"
              aria-label="Search incidents"
            />
          </div>

          <Select
            value={project}
            onChange={(event) => updateParam("project", event.target.value)}
            aria-label="Filter by project"
            className="lg:w-[230px]"
          >
            <option value="all">All projects</option>
            {projects.data?.map((item) => (
              <option
                key={item.mapping_id}
                value={`${item.tenant_id}::${item.service}`}
              >
                {item.tenant_id} / {item.service}
              </option>
            ))}
          </Select>

          <Select
            value={status}
            onChange={(event) => updateParam("status", event.target.value)}
            aria-label="Filter by status"
            className="lg:w-[180px]"
          >
            <option value="all">All statuses</option>
            {statusOptions.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </Select>

          <Select
            value={severity}
            onChange={(event) => updateParam("severity", event.target.value)}
            aria-label="Filter by severity"
            className="lg:w-[150px]"
          >
            <option value="all">All severities</option>
            {severityOptions.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </Select>

          {isFiltered ? (
            <Button variant="ghost" size="sm" onClick={clearFilters}>
              <X className="h-3.5 w-3.5" />
              Clear
            </Button>
          ) : null}
        </div>
      </Card>

      <IncidentTable
        items={items}
        total={total}
        loading={incidents.isLoading}
        error={
          incidents.error instanceof Error && items.length === 0
            ? incidents.error
            : null
        }
        onRetry={() => incidents.refetch()}
        hasNextPage={Boolean(incidents.hasNextPage)}
        isFetchingNextPage={incidents.isFetchingNextPage}
        onLoadMore={() => incidents.fetchNextPage()}
        isFiltered={isFiltered}
        emptyTitle={emptyTitle}
        emptyDescription={emptyDescription}
        emptyIcon={emptyIcon}
        emptyTone={emptyTone}
        emptyAction={
          projectCount === 0 ? (
            <Button asChild size="sm">
              <Link to="/projects?new=1">Open Projects</Link>
            </Button>
          ) : undefined
        }
        onClearFilters={clearFilters}
        onSelect={setSelected}
        selectedId={selected?.incident_id ?? null}
      />

      <IncidentPreview
        incident={selected}
        onOpenChange={(open) => {
          if (!open) setSelected(null);
        }}
      />

      {selected ? (
        <div className="fixed bottom-4 left-1/2 z-20 hidden -translate-x-1/2 lg:block">
          <Badge variant="outline" className="bg-card/90 px-3 py-1.5 backdrop-blur">
            Previewing {selected.thread_id}
          </Badge>
        </div>
      ) : null}
    </div>
  );
}
