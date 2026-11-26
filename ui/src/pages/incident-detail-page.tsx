import {
  ArrowLeft,
  Check,
  ExternalLink,
  RotateCcw,
  ShieldCheck,
  X,
} from "lucide-react";
import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { ErrorState } from "@/components/error-state";
import {
  SeverityBadge,
  StatusBadge,
} from "@/components/incidents/badges";
import { IncidentContext } from "@/components/incidents/incident-context";
import { IncidentOverview } from "@/components/incidents/incident-overview";
import { IncidentPatch } from "@/components/incidents/incident-patch";
import { IncidentPipeline } from "@/components/incidents/pipeline";
import { IncidentTimeline } from "@/components/incidents/timeline";
import { IncidentVerification } from "@/components/incidents/incident-verification";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Spinner } from "@/components/ui/spinner";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useApprovalDecision } from "@/hooks/use-approvals";
import { useIncident } from "@/hooks/use-incident";
import {
  useAcknowledgeIncident,
  useRetryIncidentFix,
  useRevertIncident,
  useVerifyIncident,
} from "@/hooks/use-incident-actions";
import { usePrincipal } from "@/hooks/use-principal";
import { formatRelative } from "@/lib/format";
import type { IncidentDetail } from "@/types/api";

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : "The API request failed.";
}

function BackLink() {
  return (
    <Link
      to="/incidents"
      className="inline-flex items-center gap-1 text-xs text-muted-foreground transition-colors hover:text-foreground"
    >
      <ArrowLeft className="h-3.5 w-3.5" />
      Incidents
    </Link>
  );
}

function DetailSkeleton() {
  return (
    <div className="space-y-6">
      <Skeleton className="h-3.5 w-20" />
      <div className="space-y-3">
        <Skeleton className="h-5 w-40" />
        <Skeleton className="h-8 w-2/3" />
        <Skeleton className="h-3 w-72" />
      </div>
      <Skeleton className="h-24 w-full" />
      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_320px]">
        <Skeleton className="h-96 w-full" />
        <Skeleton className="h-96 w-full" />
      </div>
    </div>
  );
}

function IncidentHeader({
  incident,
  onApprove,
  onReject,
  onRetry,
  onVerify,
  onRevert,
  onAcknowledge,
  approving,
  retrying,
  verifying,
  reverting,
  acknowledging,
}: {
  incident: IncidentDetail;
  onApprove: () => void;
  onReject: () => void;
  onRetry: () => void;
  onVerify: () => void;
  onRevert: () => void;
  onAcknowledge: () => void;
  approving: boolean;
  retrying: boolean;
  verifying: boolean;
  reverting: boolean;
  acknowledging: boolean;
}) {
  const terminal = ["resolved", "regressed", "rejected"].includes(incident.status);
  const acknowledged = incident.timeline.some(
    (event) => event.type === "incident.acknowledged",
  );
  const retryable =
    !incident.analysis_only &&
    !incident.pr_number &&
    !terminal &&
    ["disabled", "patch_invalid", "tests_failed", "fix_failed", "queue_failed"].includes(
      incident.fix_status ?? "",
    );
  const canVerify = Boolean(incident.pr_number) && !terminal;
  const canRevert = incident.status === "regressed" && !incident.revert_pr_url;

  return (
    <div className="space-y-4">
      <BackLink />
      <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <SeverityBadge severity={incident.severity} />
            <StatusBadge status={incident.status} />
            <span className="text-xs text-muted-foreground">
              {incident.service}
              {incident.environment ? ` · ${incident.environment}` : ""}
            </span>
          </div>
          <h1 className="mt-2 break-words text-xl font-semibold tracking-tight">
            {incident.error_class || "Unknown error"}
            {incident.file_path ? (
              <>
                <span className="font-normal text-muted-foreground"> in </span>
                <span className="font-mono text-base">
                  {incident.file_path}
                  {incident.line_number ? `:${incident.line_number}` : ""}
                </span>
              </>
            ) : null}
          </h1>
          <p className="mt-1 text-xs text-muted-foreground">
            Incident {incident.thread_id} · opened{" "}
            {formatRelative(incident.created_at)} · {incident.occurrences}{" "}
            {incident.occurrences === 1 ? "occurrence" : "occurrences"}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {incident.approval_type === "remediation" ? (
            <>
              <Button size="sm" onClick={onApprove} disabled={approving}>
                {approving ? <Spinner /> : <Check className="h-3.5 w-3.5" />}
                Approve
              </Button>
              <Button
                variant="outline"
                size="sm"
                onClick={onReject}
                disabled={approving}
              >
                <X className="h-3.5 w-3.5" />
                Reject
              </Button>
            </>
          ) : null}

          {incident.approval_type === "draft_pr" && incident.pr_url ? (
            <Button asChild size="sm">
              <a href={incident.pr_url} target="_blank" rel="noreferrer">
                Review on GitHub
                <ExternalLink className="h-3.5 w-3.5" />
              </a>
            </Button>
          ) : null}

          {incident.pr_url && incident.approval_type !== "draft_pr" ? (
            <Button asChild variant="outline" size="sm">
              <a href={incident.pr_url} target="_blank" rel="noreferrer">
                Open PR
                <ExternalLink className="h-3.5 w-3.5" />
              </a>
            </Button>
          ) : null}

          {retryable ? (
            <Button
              variant="outline"
              size="sm"
              onClick={onRetry}
              disabled={retrying}
            >
              {retrying ? <Spinner /> : <RotateCcw className="h-3.5 w-3.5" />}
              Retry fix
            </Button>
          ) : null}

          {canVerify ? (
            <Button
              variant="outline"
              size="sm"
              onClick={onVerify}
              disabled={verifying}
            >
              {verifying ? <Spinner /> : <ShieldCheck className="h-3.5 w-3.5" />}
              Check verification
            </Button>
          ) : null}

          {canRevert ? (
            <Button
              variant="outline"
              size="sm"
              onClick={onRevert}
              disabled={reverting}
            >
              {reverting ? <Spinner /> : <RotateCcw className="h-3.5 w-3.5" />}
              Create revert PR
            </Button>
          ) : null}

          {incident.revert_pr_url ? (
            <Button asChild variant="outline" size="sm">
              <a href={incident.revert_pr_url} target="_blank" rel="noreferrer">
                View revert PR
                <ExternalLink className="h-3.5 w-3.5" />
              </a>
            </Button>
          ) : null}

          {!terminal && !acknowledged ? (
            <Button
              variant="ghost"
              size="sm"
              onClick={onAcknowledge}
              disabled={acknowledging}
              title="Acknowledge incident"
            >
              {acknowledging ? <Spinner /> : <Check className="h-3.5 w-3.5" />}
              Acknowledge
            </Button>
          ) : null}
        </div>
      </div>
    </div>
  );
}

export function IncidentDetailPage() {
  const { threadId } = useParams<{ threadId: string }>();
  const incident = useIncident(threadId);
  const principal = usePrincipal();
  const approval = useApprovalDecision();
  const acknowledge = useAcknowledgeIncident(threadId ?? "");
  const retry = useRetryIncidentFix(threadId ?? "");
  const verify = useVerifyIncident(threadId ?? "");
  const revert = useRevertIncident(threadId ?? "");
  const [rejectOpen, setRejectOpen] = useState(false);
  const [revertOpen, setRevertOpen] = useState(false);

  const detail = incident.data;

  async function decide(approved: boolean) {
    if (!detail) return;
    try {
      await approval.mutateAsync({
        threadId: detail.thread_id,
        approved,
        approver: principal.data?.subject ?? "ui",
      });
      toast.success(approved ? "Incident approved." : "Incident rejected.");
    } catch (error) {
      toast.error(errorMessage(error));
      throw error;
    }
  }

  async function retryFix() {
    try {
      await retry.mutateAsync({ reason: "Retry requested from OpsFlow UI" });
      toast.success("Code fix queued. The worker will pick it up.");
    } catch (error) {
      toast.error(errorMessage(error));
    }
  }

  async function verifyIncident() {
    try {
      const result = await verify.mutateAsync({});
      if (result.status === "not_merged") {
        toast.info("The pull request is not merged yet.");
      } else if (result.status === "pending") {
        toast.info("Verification window is still open.");
      } else {
        toast.success(`Verification: ${result.status.replaceAll("_", " ")}.`);
      }
    } catch (error) {
      toast.error(errorMessage(error));
    }
  }

  async function createRevert() {
    try {
      const result = await revert.mutateAsync({
        reason: "Manual revert requested from OpsFlow UI",
      });
      toast.success(
        result.status === "exists"
          ? "A Draft revert PR already exists."
          : "Draft revert PR created.",
      );
    } catch (error) {
      toast.error(errorMessage(error));
      throw error;
    }
  }

  async function acknowledgeIncident() {
    try {
      await acknowledge.mutateAsync({ reason: "Acknowledged from OpsFlow UI" });
      toast.success("Incident acknowledged.");
    } catch (error) {
      toast.error(errorMessage(error));
    }
  }

  if (incident.isLoading) {
    return <DetailSkeleton />;
  }

  if (incident.isError || !detail) {
    return (
      <div className="space-y-6">
        <BackLink />
        <ErrorState
          title="Incident unavailable"
          message={
            incident.error
              ? errorMessage(incident.error)
              : "This incident could not be found."
          }
          onRetry={() => incident.refetch()}
        />
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <IncidentHeader
        incident={detail}
        onApprove={() => {
          void decide(true).catch(() => undefined);
        }}
        onReject={() => setRejectOpen(true)}
        onRetry={retryFix}
        onVerify={verifyIncident}
        onRevert={() => setRevertOpen(true)}
        onAcknowledge={acknowledgeIncident}
        approving={approval.isPending}
        retrying={retry.isPending}
        verifying={verify.isPending}
        reverting={revert.isPending}
        acknowledging={acknowledge.isPending}
      />

      <IncidentPipeline
        stage={detail.stage}
        status={detail.status}
        analysisOnly={detail.analysis_only}
      />

      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_320px]">
        <Tabs defaultValue="overview" className="min-w-0">
          <TabsList className="w-full justify-start overflow-x-auto">
            <TabsTrigger value="overview">Overview</TabsTrigger>
            <TabsTrigger value="timeline">Timeline</TabsTrigger>
            <TabsTrigger value="patch">Patch</TabsTrigger>
            <TabsTrigger value="verification">Verification</TabsTrigger>
          </TabsList>
          <TabsContent value="overview">
            <IncidentOverview incident={detail} />
          </TabsContent>
          <TabsContent value="timeline">
            <Card className="p-5">
              <IncidentTimeline events={detail.timeline} />
            </Card>
          </TabsContent>
          <TabsContent value="patch">
            <IncidentPatch incident={detail} />
          </TabsContent>
          <TabsContent value="verification">
            <IncidentVerification incident={detail} />
          </TabsContent>
        </Tabs>

        <aside className="lg:sticky lg:top-20 lg:self-start">
          <IncidentContext incident={detail} />
        </aside>
      </div>

      <ConfirmDialog
        open={rejectOpen}
        onOpenChange={setRejectOpen}
        title="Reject this incident?"
        description={`This marks ${detail.thread_id} as rejected and ends the remediation path. The audit log will record the decision.`}
        confirmLabel="Reject incident"
        destructive
        pending={approval.isPending}
        onConfirm={() => decide(false)}
      />

      <ConfirmDialog
        open={revertOpen}
        onOpenChange={setRevertOpen}
        title="Create a Draft revert PR?"
        description="OpsFlow will restore the fixed file to its pre-fix state and open a Draft PR for human review. It will not merge automatically."
        confirmLabel="Create revert PR"
        pending={revert.isPending}
        onConfirm={createRevert}
      />
    </div>
  );
}
