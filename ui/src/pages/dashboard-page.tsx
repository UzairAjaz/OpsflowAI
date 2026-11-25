import {
  AlertTriangle,
  CheckCircle2,
  Plus,
  TrendingDown,
} from "lucide-react";
import { Link } from "react-router-dom";

import { ErrorState } from "@/components/error-state";
import { PageHeader } from "@/components/page-header";
import { HealthStrip } from "@/components/dashboard/health-strip";
import { IncidentTrendChart } from "@/components/dashboard/incident-trend-chart";
import { MetricCard } from "@/components/dashboard/metric-card";
import { NeedsAttention } from "@/components/dashboard/needs-attention";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { useDashboardSummary, useDashboardTrend } from "@/hooks/use-dashboard";
import { useProjects } from "@/hooks/use-projects";

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : "The API request failed.";
}

export function DashboardPage() {
  const summary = useDashboardSummary();
  const trend = useDashboardTrend(7);
  const projects = useProjects();
  const noProjects = projects.data?.length === 0;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Dashboard"
        description="Operational overview across your projects."
      />

      {noProjects ? (
        <Card className="flex flex-col gap-4 p-5 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <p className="text-sm font-medium">No projects configured</p>
            <p className="mt-1 text-xs leading-5 text-muted-foreground">
              Add your first project profile to connect a repository and start
              receiving incidents.
            </p>
          </div>
          <Button asChild size="sm">
            <Link to="/settings">
              <Plus className="h-3.5 w-3.5" />
              Add project
            </Link>
          </Button>
        </Card>
      ) : null}

      {summary.isError ? (
        <ErrorState
          message={errorMessage(summary.error)}
          onRetry={() => summary.refetch()}
        />
      ) : (
        <div className="grid gap-4 sm:grid-cols-3">
          <MetricCard
            label="Open incidents"
            value={summary.data?.open ?? 0}
            hint="Currently unresolved"
            icon={AlertTriangle}
            loading={summary.isLoading}
          />
          <MetricCard
            label="Resolved · 7 days"
            value={summary.data?.resolved_last_7d ?? 0}
            hint={`${summary.data?.resolved ?? 0} resolved all time`}
            icon={CheckCircle2}
            loading={summary.isLoading}
            accent="positive"
          />
          <MetricCard
            label="Regressed · 7 days"
            value={summary.data?.regressed_last_7d ?? 0}
            hint={`${summary.data?.regressed ?? 0} regressed all time`}
            icon={TrendingDown}
            loading={summary.isLoading}
            accent="negative"
          />
        </div>
      )}

      <div className="grid gap-4 lg:grid-cols-3">
        <div className="lg:col-span-2">
          {trend.isError ? (
            <Card className="p-5">
              <ErrorState
                title="Incident trend unavailable"
                message={errorMessage(trend.error)}
                onRetry={() => trend.refetch()}
              />
            </Card>
          ) : (
            <IncidentTrendChart data={trend.data ?? []} loading={trend.isLoading} />
          )}
        </div>
        <NeedsAttention
          summary={summary.data}
          projectCount={projects.data?.length ?? 0}
          loading={summary.isLoading || projects.isLoading}
        />
      </div>

      <div>
        <div className="mb-2 flex items-center justify-between">
          <h2 className="text-sm font-medium">System health</h2>
          <span className="text-[11px] text-muted-foreground">
            Refreshes every 30 seconds
          </span>
        </div>
        <HealthStrip />
      </div>

    </div>
  );
}
