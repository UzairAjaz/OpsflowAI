import {
  Circle,
  CircleCheck,
  FlaskConical,
  GitMerge,
  GitPullRequest,
  History,
  Inbox,
  RotateCcw,
  Search,
  ShieldCheck,
  UserCheck,
  Wrench,
  type LucideIcon,
} from "lucide-react";

import { EmptyState } from "@/components/empty-state";
import { formatDateTime, formatRelative } from "@/lib/format";
import { cn } from "@/lib/utils";
import type { TimelineEvent } from "@/types/api";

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

type EventMeta = { icon: LucideIcon; tone: string };

const neutralTone = "border-border/70 bg-surface/60 text-muted-foreground";

function eventMeta(type: string): EventMeta {
  const value = type.toLowerCase();
  if (value.includes("revert")) {
    return { icon: RotateCcw, tone: "border-warning/20 bg-warning/10 text-warning" };
  }
  if (value.includes("merge")) {
    return { icon: GitMerge, tone: "border-ai/20 bg-ai/10 text-ai" };
  }
  if (value.includes("pr") || value.includes("pull")) {
    return {
      icon: GitPullRequest,
      tone: "border-ai/20 bg-ai/10 text-ai",
    };
  }
  if (value.includes("verif")) {
    return {
      icon: ShieldCheck,
      tone: "border-success/20 bg-success/10 text-success",
    };
  }
  if (value.includes("approv") || value.includes("review")) {
    return {
      icon: UserCheck,
      tone: "border-info/20 bg-info/10 text-info",
    };
  }
  if (value.includes("test") || value.includes("ci")) {
    return {
      icon: FlaskConical,
      tone: "border-info/20 bg-info/10 text-info",
    };
  }
  if (value.includes("fix") || value.includes("patch")) {
    return { icon: Wrench, tone: "border-border bg-muted/50 text-foreground" };
  }
  if (value.includes("research") || value.includes("analyz")) {
    return { icon: Search, tone: neutralTone };
  }
  if (value.includes("ack")) {
    return {
      icon: CircleCheck,
      tone: "border-success/20 bg-success/10 text-success",
    };
  }
  if (value.includes("alert") || value.includes("ingest")) {
    return { icon: Inbox, tone: neutralTone };
  }
  return { icon: Circle, tone: neutralTone };
}

const systemActors = new Set(["agent", "system", "opsflow", ""]);

function initials(actor: string): string {
  const cleaned = actor.replace(/[^a-zA-Z0-9 ]/g, " ").trim();
  if (!cleaned) return "SY";
  const parts = cleaned.split(/\s+/).filter(Boolean);
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return `${parts[0][0]}${parts[1][0]}`.toUpperCase();
}

function dayKey(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return `${date.getFullYear()}-${date.getMonth()}-${date.getDate()}`;
}

function dayLabel(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "Unknown date";
  const today = new Date();
  const yesterday = new Date();
  yesterday.setDate(today.getDate() - 1);
  if (dayKey(value) === dayKey(today.toISOString())) return "Today";
  if (dayKey(value) === dayKey(yesterday.toISOString())) return "Yesterday";
  return new Intl.DateTimeFormat("en-US", {
    month: "short",
    day: "numeric",
    year: "numeric",
  }).format(date);
}

type TimelineGroup = {
  key: string;
  label: string;
  events: TimelineEvent[];
};

function groupEvents(events: TimelineEvent[]): TimelineGroup[] {
  const groups: TimelineGroup[] = [];
  for (const event of events) {
    const key = dayKey(event.timestamp);
    const last = groups[groups.length - 1];
    if (last && last.key === key) {
      last.events.push(event);
    } else {
      groups.push({ key, label: dayLabel(event.timestamp), events: [event] });
    }
  }
  return groups;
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

  const groups = groupEvents(events);

  return (
    <div>
      {groups.map((group, groupIndex) => (
        <div key={`${group.key}-${groupIndex}`} className={cn(groupIndex > 0 && "mt-6")}>
          <div className="mb-3 flex items-center gap-2">
            <span className="text-[10px] font-medium uppercase tracking-[0.12em] text-muted-foreground">
              {group.label}
            </span>
            <span className="h-px flex-1 bg-border" />
          </div>

          {group.events.map((event, index) => {
            const meta = eventMeta(event.type);
            const Icon = meta.icon;
            const actor = event.actor || "system";
            const human = !systemActors.has(actor.toLowerCase());
            const summary = detailSummary(event.details);
            const isLast =
              groupIndex === groups.length - 1 &&
              index === group.events.length - 1;

            return (
              <div
                key={`${event.type}-${event.timestamp}-${index}`}
                className="relative flex gap-3 pb-5 last:pb-0"
              >
                <div className="flex flex-col items-center">
                  <div
                    className={cn(
                      "relative z-10 flex h-7 w-7 shrink-0 items-center justify-center rounded-full border text-[10px] font-medium",
                      human ? neutralTone : meta.tone,
                    )}
                    title={actor}
                  >
                    {human ? initials(actor) : <Icon className="h-3.5 w-3.5" />}
                  </div>
                  {!isLast ? (
                    <span className="mt-1 w-px flex-1 bg-border" aria-hidden />
                  ) : null}
                </div>

                <div className="min-w-0 flex-1 pt-0.5">
                  <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
                    <p className="min-w-0 text-xs leading-5">
                      <span className="font-medium">{actor}</span>{" "}
                      <span className="text-muted-foreground">{event.label}</span>
                    </p>
                    <time
                      className="shrink-0 text-[11px] tabular-nums text-muted-foreground"
                      title={formatDateTime(event.timestamp)}
                    >
                      {formatRelative(event.timestamp)}
                    </time>
                  </div>
                  {summary ? (
                    <p className="mt-1 break-words rounded-md border bg-muted/30 px-2 py-1 font-mono text-[10px] leading-4 text-muted-foreground">
                      {summary}
                    </p>
                  ) : null}
                </div>
              </div>
            );
          })}
        </div>
      ))}
    </div>
  );
}
