import { Badge, type BadgeProps } from "@/components/ui/badge";
import { cn } from "@/lib/utils";

const severityDot: Record<string, string> = {
  critical: "bg-critical",
  high: "bg-warning",
  medium: "bg-warning/70",
  low: "bg-info",
  info: "bg-muted-foreground/60",
};

export function severityVariant(severity: string): BadgeProps["variant"] {
  switch (severity.toLowerCase()) {
    case "critical":
      return "danger";
    case "high":
      return "warning";
    case "medium":
      return "warning";
    case "low":
      return "info";
    default:
      return "outline";
  }
}

export function statusVariant(status: string): BadgeProps["variant"] {
  switch (status) {
    case "resolved":
      return "success";
    case "resurfaced":
    case "rejected":
    case "ci_failed":
      return "danger";
    case "awaiting_routing":
    case "awaiting_approval":
    case "awaiting_review":
    case "verifying":
    case "inconclusive":
      return "warning";
    case "missing_credentials":
      return "danger";
    case "analysis_only":
      return "outline";
    case "merged":
      return "info";
    default:
      return "secondary";
  }
}

export function fixVariant(status: string | null | undefined): BadgeProps["variant"] {
  switch (status) {
    case "ci_passed":
    case "resolved":
    case "merged":
      return "success";
    case "ci_failed":
    case "tests_failed":
    case "patch_invalid":
    case "fix_failed":
    case "queue_failed":
      return "danger";
    case "generating":
    case "queued":
      return "warning";
    default:
      return "outline";
  }
}

const acronyms = new Set(["ci", "pr", "dlq", "api"]);

export function humanize(value: string | null | undefined): string {
  if (!value) return "—";
  return value
    .replaceAll("_", " ")
    .split(/\s+/)
    .filter(Boolean)
    .map((word) =>
      acronyms.has(word.toLowerCase())
        ? word.toUpperCase()
        : word.charAt(0).toUpperCase() + word.slice(1).toLowerCase(),
    )
    .join(" ");
}

export function SeverityBadge({ severity }: { severity: string }) {
  const key = severity.toLowerCase();
  return (
    <Badge variant={severityVariant(severity)} className="capitalize">
      <span
        className={cn("h-1.5 w-1.5 rounded-full", severityDot[key] ?? "bg-muted-foreground/60")}
        aria-hidden
      />
      {humanize(severity)}
    </Badge>
  );
}

export function StatusBadge({ status }: { status: string }) {
  return <Badge variant={statusVariant(status)}>{humanize(status)}</Badge>;
}

const routingSourceLabels: Record<string, string> = {
  exact_match: "Exact match",
  environment_match: "Environment match",
  fallback: "Fallback",
  unmapped: "Unmapped",
};

export function routingSourceLabel(source: string | null | undefined): string {
  if (!source) return "Not recorded";
  return routingSourceLabels[source] ?? humanize(source);
}

export function routingSourceVariant(
  source: string | null | undefined,
): BadgeProps["variant"] {
  switch (source) {
    case "exact_match":
      return "success";
    case "environment_match":
      return "info";
    case "fallback":
      return "warning";
    case "unmapped":
      return "danger";
    default:
      return "outline";
  }
}

export function RoutingSourceBadge({
  source,
}: {
  source: string | null | undefined;
}) {
  return (
    <Badge variant={routingSourceVariant(source)}>
      {routingSourceLabel(source)}
    </Badge>
  );
}

export function FixStatusBadge({
  status,
  ciStatus,
}: {
  status: string | null;
  ciStatus: string | null;
}) {
  if (ciStatus) {
    return (
      <Badge
        variant={
          ciStatus === "passed"
            ? "success"
            : ciStatus === "failed"
              ? "danger"
              : "warning"
        }
      >
        CI {humanize(ciStatus).toLowerCase()}
      </Badge>
    );
  }
  return <Badge variant={fixVariant(status)}>{humanize(status)}</Badge>;
}

export function OccurrencesBadge({ count }: { count: number }) {
  if (count <= 1) {
    return (
      <span className="font-mono text-[11px] tabular-nums text-muted-foreground">
        {count}
      </span>
    );
  }
  return (
    <Badge variant="secondary" title={`Fingerprint observed ${count} times`}>
      {count}×
    </Badge>
  );
}

export function StageBadge({ stage }: { stage: string }) {
  return <Badge variant="outline">{humanize(stage)}</Badge>;
}
