import { EmptyState } from "@/components/empty-state";
import { formatDateTime } from "@/lib/format";
import type { TimelineEvent } from "@/types/api";
import { History } from "lucide-react";

function detailSummary(details: Record<string, unknown>): string {
  if (!details || Object.keys(details).length === 0) return "";
  if (typeof details.message === "string" && details.message) {
    return details.message.slice(0, 220);
  }
  if (Array.isArray(details.errors)) {
    return details.errors.map(String).join("; ").slice(0, 220);
  }
  if (typeof details.approved === "boolean") {
    return details.approved ? "Approved by reviewer" : "Rejected by reviewer";
  }
  if (typeof details.revert_pr_number === "number") {
    return `Draft revert PR #${details.revert_pr_number}`;
  }
  if (typeof details.merge_commit_sha === "string" && details.merge_commit_sha) {
    return `PR #${details.pr_number ?? "—"} · merge ${details.merge_commit_sha.slice(0, 10)}`;
  }
  if (typeof details.commit_sha === "string" && typeof details.file === "string") {
    const line = details.line ? `:${details.line}` : "";
    const environment =
      typeof details.environment === "string" ? `${details.environment} · ` : "";
    return `${environment}${details.file}${line} · ${details.commit_sha.slice(0, 7)}`;
  }
  if (typeof details.error_fingerprint === "string" && details.error_fingerprint) {
    return `fingerprint ${details.error_fingerprint.slice(0, 90)}`;
  }
  if (typeof details.status === "string") {
    const exit =
      typeof details.exit_code === "number" ? ` · exit ${details.exit_code}` : "";
    return `${details.status}${exit}`;
  }
  if (typeof details.pr_url === "string") return details.pr_url;
  if (typeof details.reason === "string") return details.reason.slice(0, 220);
  if (typeof details.error === "string") return details.error.slice(0, 220);
  return JSON.stringify(details).slice(0, 220);
}

export function IncidentTimeline({ events }: { events: TimelineEvent[] }) {
  if (events.length === 0) {
    return (
      <EmptyState
        icon={History}
        title="No timeline events"
        description="Events will appear here as the incident moves through the pipeline."
      />
    );
  }

  return (
    <div className="space-y-0">
      {events.map((event, index) => {
        const summary = detailSummary(event.details);
        return (
          <div
            key={`${event.type}-${event.timestamp}-${index}`}
            className="relative flex gap-3 pb-5 last:pb-0"
          >
            <div className="flex flex-col items-center">
              <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-foreground/60" />
              {index < events.length - 1 ? (
                <span className="mt-1 w-px flex-1 bg-border" />
              ) : null}
            </div>
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <p className="text-xs font-medium">{event.label}</p>
                <span className="text-[11px] tabular-nums text-muted-foreground">
                  {formatDateTime(event.timestamp)}
                </span>
              </div>
              <p className="mt-0.5 text-[11px] text-muted-foreground">
                by {event.actor || "system"}
              </p>
              {summary ? (
                <p className="mt-1 break-words text-[11px] leading-5 text-muted-foreground">
                  {summary}
                </p>
              ) : null}
            </div>
          </div>
        );
      })}
    </div>
  );
}
