import {
  ArrowRight,
  CheckCircle2,
  ShieldAlert,
  Sparkles,
  TriangleAlert,
} from "lucide-react";
import { Link } from "react-router-dom";

import { Button } from "@/components/ui/button";
import { useHealth } from "@/hooks/use-health";
import { cn } from "@/lib/utils";
import type { DashboardSummary } from "@/types/api";

type StatusBannerProps = {
  summary: DashboardSummary | undefined;
  projectCount: number;
  loading?: boolean;
};

function overallStatus(statuses: string[]): string {
  if (!statuses.length) return "unknown";
  if (statuses.includes("down")) return "down";
  if (statuses.includes("degraded") || statuses.includes("unknown")) {
    return "degraded";
  }
  return "ok";
}

export function StatusBanner({
  summary,
  projectCount,
  loading = false,
}: StatusBannerProps) {
  const health = useHealth();
  const overall = overallStatus(
    health.data?.integrations.map((item) => item.status) ?? [],
  );

  const noProjects = !loading && projectCount === 0;
  const open = summary?.open ?? 0;
  const awaitingReview = summary?.awaiting_review ?? 0;

  let tone: "positive" | "warning" | "critical" | "neutral" = "positive";
  let eyebrow = "Mission control";
  let title = "All systems operational";
  let description =
    "No open incidents. The remediation pipeline is clear and ready.";
  let icon = CheckCircle2;
  let href = "/incidents";
  let action = "Open incident queue";

  if (loading) {
    tone = "neutral";
    eyebrow = "Loading";
    title = "Loading mission control";
    description = "Reading projects, incidents, and integration health.";
    icon = Sparkles;
  } else if (noProjects) {
    tone = "neutral";
    eyebrow = "Getting started";
    title = "Connect your first project";
    description =
      "Add a repository profile and environment route so OpsFlow can turn real errors into reviewable Draft PRs.";
    icon = Sparkles;
    href = "/projects?new=1";
    action = "Add a project";
  } else if (open > 0) {
    tone = "critical";
    eyebrow = "Attention required";
    title = `${open} open incident${open === 1 ? "" : "s"}`;
    description =
      "One or more incidents are still moving through the remediation pipeline. Review the queue and unblock the next action.";
    icon = TriangleAlert;
    href = "/incidents";
    action = "Open incident queue";
  } else if (awaitingReview > 0) {
    tone = "warning";
    eyebrow = "Review queue";
    title = `${awaitingReview} Draft PR${awaitingReview === 1 ? "" : "s"} ready for review`;
    description =
      "The pipeline is clear, but AI-generated fixes are waiting for a human decision on GitHub.";
    icon = ShieldAlert;
    href = "/approvals";
    action = "Review Draft PRs";
  } else if (overall === "down") {
    tone = "critical";
    eyebrow = "Integration health";
    title = "An integration is down";
    description =
      "Ingestion can continue, but remediation or verification may be blocked until the integration recovers.";
    icon = TriangleAlert;
    href = "/settings";
    action = "Open system health";
  } else if (overall === "degraded") {
    tone = "warning";
    eyebrow = "Integration health";
    title = "The control plane is degraded";
    description =
      "One or more integrations are reporting a degraded state. Check the health panel for details.";
    icon = ShieldAlert;
    href = "/settings";
    action = "Open system health";
  } else if (overall === "unknown") {
    tone = "neutral";
    eyebrow = "Integration health";
    title = "Health checks are pending";
    description =
      "The control plane is up, but integration health has not reported yet.";
    icon = ShieldAlert;
    href = "/settings";
    action = "Open system health";
  }

  const toneStyles = {
    positive: {
      panel: "border-success/20 bg-success/[0.055]",
      icon: "border-success/25 bg-success/10 text-success",
      glow: "from-success/20",
      eyebrow: "text-success",
    },
    warning: {
      panel: "border-warning/20 bg-warning/[0.055]",
      icon: "border-warning/25 bg-warning/10 text-warning",
      glow: "from-warning/20",
      eyebrow: "text-warning",
    },
    critical: {
      panel: "border-critical/20 bg-critical/[0.055]",
      icon: "border-critical/25 bg-critical/10 text-critical",
      glow: "from-critical/20",
      eyebrow: "text-critical",
    },
    neutral: {
      panel: "border-ai/20 bg-ai/[0.055]",
      icon: "border-ai/20 bg-ai/10 text-ai shadow-[0_0_16px_hsl(var(--primary)/0.14)]",
      glow: "from-ai/20",
      eyebrow: "text-ai",
    },
  }[tone];

  const Icon = icon;

  return (
    <div
      className={cn(
        "relative overflow-hidden rounded-2xl border p-5 shadow-panel sm:p-6",
        toneStyles.panel,
      )}
    >
      <div className="bg-grid pointer-events-none absolute inset-0 opacity-40" />
      <div
        className={cn(
          "pointer-events-none absolute -right-20 -top-24 h-64 w-64 rounded-full bg-gradient-to-b to-transparent blur-3xl",
          toneStyles.glow,
        )}
      />
      <div className="relative flex flex-col gap-5 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex min-w-0 items-start gap-4">
          <div
            className={cn(
              "flex h-11 w-11 shrink-0 items-center justify-center rounded-xl border",
              toneStyles.icon,
            )}
          >
            <Icon className="h-5 w-5" />
          </div>
          <div className="min-w-0">
            <p
              className={cn(
                "text-[10px] font-semibold uppercase tracking-[0.18em]",
                toneStyles.eyebrow,
              )}
            >
              {eyebrow}
            </p>
            <h2 className="mt-1 text-xl font-semibold tracking-[-0.02em]">
              {title}
            </h2>
            <p className="mt-1.5 max-w-2xl text-[12px] leading-5 text-muted-foreground">
              {description}
            </p>
          </div>
        </div>
        {loading ? (
          <Button size="sm" variant="outline" className="shrink-0" disabled>
            Loading…
          </Button>
        ) : (
          <Button asChild size="sm" className="shrink-0">
            <Link to={href}>
              {action}
              <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          </Button>
        )}
      </div>
    </div>
  );
}
