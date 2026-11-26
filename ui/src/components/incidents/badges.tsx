import { Badge, type BadgeProps } from "@/components/ui/badge";

export function severityVariant(severity: string): BadgeProps["variant"] {
  switch (severity.toLowerCase()) {
    case "critical":
      return "danger";
    case "high":
      return "warning";
    case "medium":
      return "secondary";
    default:
      return "outline";
  }
}

export function statusVariant(status: string): BadgeProps["variant"] {
  switch (status) {
    case "resolved":
      return "success";
    case "regressed":
    case "rejected":
    case "ci_failed":
      return "danger";
    case "awaiting_approval":
    case "awaiting_review":
    case "verifying":
      return "warning";
    case "analysis_only":
      return "outline";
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
  return (
    <Badge variant={severityVariant(severity)}>
      {humanize(severity)}
    </Badge>
  );
}

export function StatusBadge({ status }: { status: string }) {
  return <Badge variant={statusVariant(status)}>{humanize(status)}</Badge>;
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
      <Badge variant={ciStatus === "passed" ? "success" : ciStatus === "failed" ? "danger" : "warning"}>
        CI {humanize(ciStatus).toLowerCase()}
      </Badge>
    );
  }
  return <Badge variant={fixVariant(status)}>{humanize(status)}</Badge>;
}

export function OccurrencesBadge({ count }: { count: number }) {
  if (count <= 1) {
    return (
      <span className="text-[11px] tabular-nums text-muted-foreground">{count}</span>
    );
  }
  return (
    <Badge variant="secondary" title={`Same fingerprint observed ${count} times`}>
      {count}×
    </Badge>
  );
}

export function StageBadge({ stage }: { stage: string }) {
  return <Badge variant="outline">{humanize(stage)}</Badge>;
}
