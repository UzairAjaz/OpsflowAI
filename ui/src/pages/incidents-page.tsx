import { Plus, Search, X } from "lucide-react";
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";

import { PageHeader } from "@/components/page-header";
import { IncidentTable } from "@/components/incidents/incident-table";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { useDebouncedValue } from "@/hooks/use-debounced-value";
import { useIncidents } from "@/hooks/use-incidents";
import { useProjects } from "@/hooks/use-projects";

const statusOptions = [
  { value: "awaiting_approval", label: "Awaiting approval" },
  { value: "awaiting_review", label: "Awaiting review" },
  { value: "ci_failed", label: "CI failed" },
  { value: "verifying", label: "Verifying" },
  { value: "merged", label: "Merged" },
  { value: "resolved", label: "Resolved" },
  { value: "regressed", label: "Regressed" },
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
  const [project, setProject] = useState("all");
  const [status, setStatus] = useState("all");
  const [severity, setSeverity] = useState("all");
  const [search, setSearch] = useState("");
  const debouncedSearch = useDebouncedValue(search, 300);

  const filters = useMemo(() => {
    const [tenantId, service] =
      project === "all" ? [undefined, undefined] : project.split("::");
    return {
      tenantId,
      service,
      status: status === "all" ? undefined : status,
      severity: severity === "all" ? undefined : severity,
      search: debouncedSearch,
    };
  }, [project, status, severity, debouncedSearch]);

  const incidents = useIncidents(filters);
  const items = incidents.data?.pages.flatMap((page) => page.items) ?? [];
  const total = incidents.data?.pages[0]?.total ?? 0;
  const isFiltered =
    project !== "all" ||
    status !== "all" ||
    severity !== "all" ||
    search.trim().length > 0;
  const projectCount = projects.data?.length ?? 0;

  function clearFilters() {
    setProject("all");
    setStatus("all");
    setSeverity("all");
    setSearch("");
  }

  const emptyTitle =
    projectCount === 0
      ? "No projects configured"
      : isFiltered
        ? "No incidents match these filters"
        : "No incidents yet";
  const emptyDescription =
    projectCount === 0
      ? "Add a project profile in Settings so alerts can be linked to a repository."
      : isFiltered
        ? "Try clearing the search or widening the project, status, or severity filters."
        : "Alerts from CloudWatch will appear here as OpsFlow processes them.";

  return (
    <div className="space-y-6">
      <PageHeader
        title="Incidents"
        description="Every alert from ingestion through verification."
        actions={
          <Button asChild variant="outline" size="sm">
            <Link to="/settings">
              <Plus className="h-3.5 w-3.5" />
              Add project
            </Link>
          </Button>
        }
      />

      <Card className="p-3">
        <div className="flex flex-col gap-2 lg:flex-row lg:items-center">
          <div className="relative min-w-0 flex-1">
            <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted-foreground" />
            <Input
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              placeholder="Search error, file, thread, or PR"
              className="pl-8"
              aria-label="Search incidents"
            />
          </div>

          <Select
            value={project}
            onChange={(event) => setProject(event.target.value)}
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
            onChange={(event) => setStatus(event.target.value)}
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
            onChange={(event) => setSeverity(event.target.value)}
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
        emptyAction={
          projectCount === 0 ? (
            <Button asChild size="sm">
              <Link to="/settings">Open Settings</Link>
            </Button>
          ) : undefined
        }
        onClearFilters={clearFilters}
      />
    </div>
  );
}
