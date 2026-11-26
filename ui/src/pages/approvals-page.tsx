import { CheckCircle2, ExternalLink } from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
import { PageHeader } from "@/components/page-header";
import {
  humanize,
  OccurrencesBadge,
  SeverityBadge,
} from "@/components/incidents/badges";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Spinner } from "@/components/ui/spinner";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { useApprovalDecision, useApprovals } from "@/hooks/use-approvals";
import { usePrincipal } from "@/hooks/use-principal";
import { formatDateTime, formatRelative } from "@/lib/format";
import type { ApprovalQueueItem } from "@/types/api";

type RejectTarget = Pick<ApprovalQueueItem, "thread_id" | "service">;

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : "The API request failed.";
}

export function ApprovalsPage() {
  const approvals = useApprovals();
  const principal = usePrincipal();
  const decision = useApprovalDecision();
  const navigate = useNavigate();
  const [rejectTarget, setRejectTarget] = useState<RejectTarget | null>(null);

  const items = approvals.data?.items ?? [];

  async function decide(threadId: string, approved: boolean): Promise<void> {
    try {
      await decision.mutateAsync({
        threadId,
        approved,
        approver: principal.data?.subject ?? "ui",
      });
      toast.success(
        approved ? `Approved ${threadId}.` : `Rejected ${threadId}.`,
      );
    } catch (error) {
      toast.error(errorMessage(error));
      throw error;
    }
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="Approvals"
        description="Remediation approvals and Draft PRs waiting for a reviewer."
      />

      {approvals.isLoading ? (
        <Card className="space-y-3 p-5">
          {Array.from({ length: 4 }).map((_, index) => (
            <Skeleton key={index} className="h-10 w-full" />
          ))}
        </Card>
      ) : approvals.isError ? (
        <Card className="p-5">
          <ErrorState
            title="Approvals unavailable"
            message={errorMessage(approvals.error)}
            onRetry={() => approvals.refetch()}
          />
        </Card>
      ) : items.length === 0 ? (
        <Card className="p-5">
          <EmptyState
            icon={CheckCircle2}
            title="No approvals waiting"
            description="Remediation approvals and Draft PRs awaiting review will appear here."
          />
        </Card>
      ) : (
        <Card className="overflow-hidden">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead className="w-[130px]">Type</TableHead>
                <TableHead className="w-[150px]">Project</TableHead>
                <TableHead>Error</TableHead>
                <TableHead className="w-[100px]">Severity</TableHead>
                <TableHead className="w-[110px]">CI / Fix</TableHead>
                <TableHead className="w-[90px]">Occurrences</TableHead>
                <TableHead className="w-[100px]">Age</TableHead>
                <TableHead className="w-[220px] text-right">Action</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {items.map((item) => (
                <TableRow
                  key={item.thread_id}
                  className="cursor-pointer"
                  tabIndex={0}
                  onClick={() => navigate(`/incidents/${item.thread_id}`)}
                  onKeyDown={(event) => {
                    if (event.key === "Enter" || event.key === " ") {
                      event.preventDefault();
                      navigate(`/incidents/${item.thread_id}`);
                    }
                  }}
                >
                  <TableCell>
                    <Badge
                      variant={
                        item.approval_type === "remediation"
                          ? "warning"
                          : "secondary"
                      }
                    >
                      {item.approval_type === "remediation"
                        ? "Remediation"
                        : "Draft PR"}
                    </Badge>
                  </TableCell>
                  <TableCell>
                    <div className="text-xs font-medium">{item.service}</div>
                    <div className="mt-0.5 text-[11px] text-muted-foreground">
                      {item.tenant_id}
                    </div>
                  </TableCell>
                  <TableCell>
                    <div className="max-w-[320px]">
                      <p className="truncate text-xs font-medium">
                        {item.error_class || "Unknown error"}
                      </p>
                      <p className="truncate text-[11px] text-muted-foreground">
                        {item.error_message || "No message recorded"}
                      </p>
                    </div>
                  </TableCell>
                  <TableCell>
                    <SeverityBadge severity={item.severity} />
                  </TableCell>
                  <TableCell>
                    {item.ci_status ? (
                      <Badge
                        variant={
                          item.ci_status === "passed"
                            ? "success"
                            : item.ci_status === "failed"
                              ? "danger"
                              : "warning"
                        }
                      >
                        CI {humanize(item.ci_status).toLowerCase()}
                      </Badge>
                    ) : (
                      <Badge variant="outline">{humanize(item.fix_status)}</Badge>
                    )}
                  </TableCell>
                  <TableCell>
                    <OccurrencesBadge count={item.occurrences} />
                  </TableCell>
                  <TableCell>
                    <span
                      className="text-[11px] text-muted-foreground"
                      title={formatDateTime(
                        item.approval_requested_at || item.created_at,
                      )}
                    >
                      {formatRelative(
                        item.approval_requested_at || item.created_at,
                      )}
                    </span>
                  </TableCell>
                  <TableCell>
                    <div
                      className="flex justify-end gap-2"
                      onClick={(event) => event.stopPropagation()}
                      onKeyDown={(event) => event.stopPropagation()}
                    >
                      {item.approval_type === "remediation" ? (
                        <>
                          <Button
                            size="sm"
                            onClick={() => {
                              void decide(item.thread_id, true).catch(
                                () => undefined,
                              );
                            }}
                            disabled={decision.isPending}
                          >
                            {decision.isPending ? <Spinner /> : null}
                            Approve
                          </Button>
                          <Button
                            variant="outline"
                            size="sm"
                            onClick={() => setRejectTarget(item)}
                            disabled={decision.isPending}
                          >
                            Reject
                          </Button>
                        </>
                      ) : item.pr_url ? (
                        <Button asChild variant="outline" size="sm">
                          <a
                            href={item.pr_url}
                            target="_blank"
                            rel="noreferrer"
                            onClick={(event) => event.stopPropagation()}
                          >
                            Review on GitHub
                            <ExternalLink className="h-3 w-3" />
                          </a>
                        </Button>
                      ) : (
                        <span className="text-[11px] text-muted-foreground">
                          Waiting for PR
                        </span>
                      )}
                    </div>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </Card>
      )}

      <ConfirmDialog
        open={Boolean(rejectTarget)}
        onOpenChange={(open) => {
          if (!open) setRejectTarget(null);
        }}
        title="Reject this incident?"
        description={
          rejectTarget
            ? `This marks ${rejectTarget.thread_id} as rejected and ends the remediation path. The decision is written to the audit log.`
            : ""
        }
        confirmLabel="Reject incident"
        destructive
        pending={decision.isPending}
        onConfirm={async () => {
          if (rejectTarget) {
            await decide(rejectTarget.thread_id, false);
          }
        }}
      />
    </div>
  );
}
