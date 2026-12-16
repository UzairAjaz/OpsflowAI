import {
  AlertTriangle,
  CheckCircle2,
  Inbox,
  Plus,
  TrendingDown,
} from "lucide-react";
import { Link, useNavigate } from "react-router-dom";
import { useEffect } from "react";

import { ErrorState } from "@/components/error-state";
import { PageHeader } from "@/components/page-header";
import { HealthStrip } from "@/components/dashboard/health-strip";
import { IncidentTrendChart } from "@/components/dashboard/incident-trend-chart";
import { MetricCard } from "@/components/dashboard/metric-card";
import { NeedsAttention } from "@/components/dashboard/needs-attention";
import { OnboardingCard } from "@/components/dashboard/onboarding-card";
import { RecentIncidents } from "@/components/dashboard/recent-incidents";

import { Button } from "@/components/ui/button";
import { useDashboardSummary, useDashboardTrend } from "@/hooks/use-dashboard";
import { usePrincipal } from "@/hooks/use-principal";
import { useProjects } from "@/hooks/use-projects";
import { isOnboardingSkipped } from "@/lib/onboarding";
import { canManageWorkspace } from "@/lib/permissions";

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : "The API request failed.";
}

export function DashboardPage() {
  const navigate = useNavigate();
  const summary = useDashboardSummary();
  const trend = useDashboardTrend(7);
  const projects = useProjects();
  const principal = usePrincipal();
  const canManage = canManageWorkspace(principal.data?.role);
  const noProjects = !projects.isLoading && projects.data?.length === 0;
  const tenantId = principal.data?.tenant_id;

  useEffect(() => {
    if (
      !projects.isLoading &&
      !projects.isError &&
      (projects.data?.length ?? 0) === 0 &&
      principal.data &&
      !isOnboardingSkipped(tenantId)
    ) {
      navigate("/onboarding", { replace: true });
    }
  }, [
    navigate,
    principal.data,
    projects.data,
    projects.isError,
    projects.isLoading,
    tenantId,
  ]);
  const points = trend.data ?? [];
  const series = (key: "open" | "resolved" | "resurfaced") =>
    points.map((point) => point[key]);
  const delta = (key: "open" | "resolved" | "resurfaced") => {
    if (points.length < 2) return null;
    return points[points.length - 1][key] - points[0][key];
  };

  return (
    <div className="space-y-5">
      <PageHeader
        eyebrow="Local workspace"
        title="Mission control"
        description="A live view of incident intake, AI remediation, and post-merge verification."
        actions={
          <>
            <Button asChild variant="outline" size="sm">
              <Link to="/incidents">
                <Inbox className="h-3.5 w-3.5" />
                Incident queue
              </Link>
            </Button>
            {canManage ? (
              <Button asChild size="sm">
                <Link to="/projects?new=1">
                  <Plus className="h-3.5 w-3.5" />
                  Add project
                </Link>
              </Button>
            ) : null}
          </>
        }
      />

      {noProjects ? (
        <OnboardingCard />
      ) : (
        <>
          {summary.isError ? (
            <ErrorState
              message={errorMessage(summary.error)}
              onRetry={() => summary.refetch()}
            />
          ) : (
            <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
              <MetricCard
                label="Open incidents"
                value={summary.data?.open ?? 0}
                hint="Currently unresolved"
                icon={AlertTriangle}
                loading={summary.isLoading}
                accent="negative"
                trend={series("open")}
                delta={delta("open")}
                className="border-critical/20 bg-critical/[0.055] hover:border-critical/35"
              />
              <MetricCard
                label="Resolved · 7 days"
                value={summary.data?.resolved_last_7d ?? 0}
                hint={`${summary.data?.resolved ?? 0} resolved all time`}
                icon={CheckCircle2}
                loading={summary.isLoading}
                accent="positive"
                trend={series("resolved")}
                delta={delta("resolved")}
              />
              <MetricCard
                label="Resurfaced · 7 days"
                value={summary.data?.resurfaced_last_7d ?? 0}
                hint={`${summary.data?.resurfaced ?? 0} resurfaced all time`}
                icon={TrendingDown}
                loading={summary.isLoading}
                accent="negative"
                trend={series("resurfaced")}
                delta={delta("resurfaced")}
              />
              <MetricCard
                label="Awaiting review"
                value={summary.data?.awaiting_review ?? 0}
                hint="Draft PRs needing a human"
                icon={Inbox}
                loading={summary.isLoading}
                accent="ai"
              />
            </div>
          )}

          <div className="grid gap-4 xl:grid-cols-[minmax(0,1.6fr)_minmax(340px,0.9fr)]">
            <div className="min-w-0">
              {trend.isError ? (
                <div className="rounded-2xl border border-border/80 bg-card/70 p-5">
                  <ErrorState
                    title="Incident trend unavailable"
                    message={errorMessage(trend.error)}
                    onRetry={() => trend.refetch()}
                  />
                </div>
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

          <div className="grid gap-4 xl:grid-cols-[minmax(0,1.6fr)_minmax(340px,0.9fr)]">
            <RecentIncidents />
            <div className="rounded-2xl border border-border/80 bg-card/60 p-5 shadow-panel">
              <p className="mono-label">Pipeline</p>
              <h3 className="mt-2 text-sm font-semibold">Remediation flow</h3>
              <p className="mt-1 text-[11px] leading-5 text-muted-foreground">
                Every incident moves through the same evidence chain before a
                human sees a Draft PR.
              </p>
              <div className="mt-4 space-y-2">
                {[
                  "Ingested from CloudWatch → SQS",
                  "Routed to the correct target branch",
                  "Patch generated by local Ollama",
                  "Validated, secret-scanned, and tested",
                  "Draft PR opened for human review",
                  "Fingerprint verified after merge",
                ].map((step, index) => (
                  <div
                    key={step}
                    className="flex items-center gap-2.5 rounded-lg border border-border/50 bg-surface/30 px-3 py-2"
                  >
                    <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full border border-border/70 font-mono text-[9px] text-muted-foreground">
                      {index + 1}
                    </span>
                    <span className="text-[11px] text-muted-foreground">
                      {step}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </>
      )}

      <div>
        <div className="mb-2 flex items-center justify-between">
          <h2 className="text-sm font-medium">System health</h2>
          <span className="text-[10px] text-muted-foreground">
            Refreshes every 30 seconds
          </span>
        </div>
        <HealthStrip />
      </div>
    </div>
  );
}
