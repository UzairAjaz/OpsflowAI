import {
  ArrowUpRight,
  Check,
  Clock3,
  ExternalLink,
  GitPullRequest,
  ShieldCheck,
  ShieldX,
  Sparkles,
  X,
} from "lucide-react";
import { useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
import { PageHeader } from "@/components/page-header";
import {
  humanize,
  SeverityBadge,
} from "@/components/incidents/badges";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { useApprovalDecision, useApprovals } from "@/hooks/use-approvals";
import { usePrincipal } from "@/hooks/use-principal";
import { formatDateTime, formatRelative } from "@/lib/format";
import { canDecideApprovals } from "@/lib/permissions";
import { notifyError, notifySuccess } from "@/lib/toast";
import { cn } from "@/lib/utils";
import type { ApprovalQueueItem } from "@/types/api";

type Filter = "all" | "remediation" | "draft_pr";

const filters: Array<{ id: Filter; label: string }> = [
  { id: "all", label: "All" },
  { id: "remediation", label: "Remediation" },
  { id: "draft_pr", label: "Draft PRs" },
];

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : "The API request failed.";
}

function ApprovalCard({
  item,
  index,
  pending,
  canDecide,
  onApprove,
  onReject,
}: {
  item: ApprovalQueueItem;
  index: number;
  pending: boolean;
  canDecide: boolean;
  onApprove: () => void;
  onReject: () => void;
}) {
  const navigate = useNavigate();
  const isDraft = item.approval_type === "draft_pr";
  const tone = isDraft ? "ai" : "warning";

  return (
    <Card
      className="group overflow-hidden transition-colors hover:border-border"
      style={{ animationDelay: `${index * 35}ms` }}
    >
      <div className="flex flex-col gap-4 p-5 lg:flex-row lg:items-start lg:justify-between">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <Badge variant={tone}>
              {isDraft ? (
                <GitPullRequest className="h-2.5 w-2.5" />
              ) : (
                <ShieldCheck className="h-2.5 w-2.5" />
              )}
              {isDraft ? "Draft PR" : "Remediation"}
            </Badge>
            <SeverityBadge severity={item.severity} />
            <span className="text-[10px] text-muted-foreground">
              {item.tenant_id} / {item.service}
            </span>
            <span className="ml-auto inline-flex items-center gap-1 text-[10px] text-muted-foreground">
              <Clock3 className="h-3 w-3" />
              {formatRelative(item.approval_requested_at ?? item.created_at)}
            </span>
          </div>

          <button
            type="button"
            onClick={() => navigate(`/incidents/${item.thread_id}`)}
            className="mt-3 block w-full text-left"
          >
            <p className="truncate text-[16px] font-semibold tracking-[-0.02em]">
              {item.error_class || "Unknown error"}
            </p>
            <p className="mt-1 line-clamp-2 max-w-3xl text-[11px] leading-5 text-muted-foreground">
              {item.error_message || "No error message recorded."}
            </p>
          </button>

          <div className="mt-4 flex flex-wrap items-center gap-3 text-[10px] text-muted-foreground">
            <span className="inline-flex items-center gap-1">
              <Sparkles className="h-3 w-3 text-ai" />
              {isDraft
                ? item.ci_status
                  ? `CI ${item.ci_status}`
                  : "AI patch ready"
                : humanize(item.fix_status)}
            </span>
            <span>·</span>
            <span>{item.occurrences}× observed</span>
            <span>·</span>
            <span>opened {formatDateTime(item.created_at)}</span>
            <span className="font-mono text-muted-foreground/60">
              {item.thread_id}
            </span>
          </div>
        </div>

        <div className="flex shrink-0 flex-wrap items-center gap-2 lg:flex-col lg:items-stretch">
          {isDraft ? (
            item.pr_url ? (
              <Button asChild size="sm">
                <a href={item.pr_url} target="_blank" rel="noreferrer">
                  Review on GitHub
                  <ExternalLink className="h-3.5 w-3.5" />
                </a>
              </Button>
            ) : (
              <Badge variant="outline">Waiting for PR</Badge>
            )
          ) : canDecide ? (
            <>
              <Button size="sm" onClick={onApprove} disabled={pending}>
                {pending ? null : <Check className="h-3.5 w-3.5" />}
                Approve
              </Button>
              <Button
                variant="outline"
                size="sm"
                onClick={onReject}
                disabled={pending}
              >
                <X className="h-3.5 w-3.5" />
                Reject
              </Button>
            </>
          ) : (
            <Badge variant="outline">Awaiting approver</Badge>
          )}
          <Button asChild variant="ghost" size="sm" className="lg:mt-1">
            <Link to={`/incidents/${item.thread_id}`}>
              View incident
              <ArrowUpRight className="h-3.5 w-3.5" />
            </Link>
          </Button>
        </div>
      </div>
    </Card>
  );
}

export function ApprovalsPage() {
  const approvals = useApprovals();
  const principal = usePrincipal();
  const decision = useApprovalDecision();
  const canDecide = canDecideApprovals(principal.data?.role);
  const [filter, setFilter] = useState<Filter>("all");
  const [rejectTarget, setRejectTarget] = useState<ApprovalQueueItem | null>(null);

  const items = approvals.data?.items ?? [];
  const filtered = useMemo(
    () =>
      filter === "all" ? items : items.filter((item) => item.approval_type === filter),
    [items, filter],
  );
  const counts = useMemo(
    () => ({
      all: items.length,
      remediation: items.filter((item) => item.approval_type === "remediation")
        .length,
      draft_pr: items.filter((item) => item.approval_type === "draft_pr").length,
    }),
    [items],
  );

  async function decide(item: ApprovalQueueItem, approved: boolean): Promise<void> {
    try {
      await decision.mutateAsync({
        threadId: item.thread_id,
        approved,
        approver: principal.data?.subject ?? "ui",
      });
      notifySuccess(
        approved
          ? `Approved ${item.thread_id}.`
          : `Rejected ${item.thread_id}.`,
      );
    } catch (error) {
      notifyError(errorMessage(error));
      throw error;
    }
  }

  return (
    <div className="space-y-5">
      <PageHeader
        eyebrow="Human in the loop"
        title="Approvals"
        description="Review AI-generated remediation work and the Draft PRs waiting for a human decision."
      />

      <Card className="overflow-hidden">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border/60 px-3 py-2.5">
          <div className="flex items-center gap-1">
            {filters.map((item) => (
              <button
                key={item.id}
                type="button"
                onClick={() => setFilter(item.id)}
                className={cn(
                  "inline-flex items-center gap-2 rounded-lg px-3 py-1.5 text-[11px] font-medium transition-colors",
                  filter === item.id
                    ? "bg-primary/10 text-foreground shadow-[inset_0_0_0_1px_hsl(var(--primary)/0.2)]"
                    : "text-muted-foreground hover:bg-accent/40 hover:text-foreground",
                )}
              >
                {item.label}
                <span className="rounded-full bg-surface px-1.5 py-0.5 font-mono text-[9px] text-muted-foreground">
                  {counts[item.id]}
                </span>
              </button>
            ))}
          </div>
          <div className="flex items-center gap-2 text-[10px] text-muted-foreground">
            <span className="live-dot" />
            Refreshes every 20 seconds
          </div>
        </div>

        <div className="p-3">
          {approvals.isLoading ? (
            <div className="space-y-2">
              {Array.from({ length: 3 }).map((_, index) => (
                <Skeleton key={index} className="h-32 w-full rounded-2xl" />
              ))}
            </div>
          ) : approvals.isError ? (
            <ErrorState
              title="Approvals unavailable"
              message={errorMessage(approvals.error)}
              onRetry={() => approvals.refetch()}
            />
          ) : filtered.length === 0 ? (
            <EmptyState
              icon={ShieldX}
              tone="positive"
              title="Approvals queue is empty"
              description="Remediation approvals and Draft PRs awaiting review will appear here."
            />
          ) : (
            <div className="space-y-2.5">
              {filtered.map((item, index) => (
                <ApprovalCard
                  key={item.thread_id}
                  item={item}
                  index={index}
                  pending={decision.isPending}
                  canDecide={canDecide}
                  onApprove={() => {
                    void decide(item, true).catch(() => undefined);
                  }}
                  onReject={() => setRejectTarget(item)}
                />
              ))}
            </div>
          )}
        </div>
      </Card>

      {canDecide ? (
        <ConfirmDialog
          open={Boolean(rejectTarget)}
          onOpenChange={(open) => {
            if (!open) setRejectTarget(null);
          }}
          title="Reject this incident?"
          description={
            rejectTarget
              ? `This marks ${rejectTarget.thread_id} as rejected and ends the remediation path. The audit log will record the decision.`
              : ""
          }
          confirmLabel="Reject incident"
          destructive
          pending={decision.isPending}
          onConfirm={async () => {
            if (!rejectTarget) return;
            await decide(rejectTarget, false);
            setRejectTarget(null);
          }}
        />
      ) : null}
    </div>
  );
}
