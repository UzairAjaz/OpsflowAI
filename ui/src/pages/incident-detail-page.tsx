import {
  ArrowLeft,
  Check,
  Clock3,
  ExternalLink,
  FileCode2,
  GitBranch,
  RotateCcw,
  ShieldCheck,
  Sparkles,
  X,
} from "lucide-react";
import { useState, type ReactNode } from "react";
import { Link, useParams } from "react-router-dom";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { ErrorState } from "@/components/error-state";
import {
  SeverityBadge,
  StatusBadge,
} from "@/components/incidents/badges";
import { IncidentContext } from "@/components/incidents/incident-context";
import { IncidentMemory } from "@/components/incidents/incident-memory";
import { IncidentOverview } from "@/components/incidents/incident-overview";
import { IncidentPatch } from "@/components/incidents/incident-patch";
import { IncidentPipeline } from "@/components/incidents/pipeline";
import { IncidentRouting } from "@/components/incidents/incident-routing";
import { IncidentTimeline } from "@/components/incidents/timeline";
import { IncidentVerification } from "@/components/incidents/incident-verification";
import { Badge } from "@/components/ui/badge";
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
import {
  canDecideApprovals,
  canManageWorkspace,
  canRespondToIncidents,
} from "@/lib/permissions";
import { notifyError, notifyInfo, notifySuccess } from "@/lib/toast";
import { cn } from "@/lib/utils";
import type { IncidentDetail } from "@/types/api";

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : "The API request failed.";
}

function BackLink() {
  return (
    <Link
      to="/incidents"
      className="inline-flex items-center gap-1 text-[11px] text-muted-foreground transition-colors hover:text-foreground"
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
      <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
        <div className="space-y-3">
          <div className="flex gap-2">
            <Skeleton className="h-5 w-20 rounded-full" />
            <Skeleton className="h-5 w-24 rounded-full" />
            <Skeleton className="h-4 w-28" />
          </div>
          <Skeleton className="h-8 w-[460px] max-w-full" />
          <Skeleton className="h-3 w-80" />
        </div>
        <div className="flex gap-2">
          <Skeleton className="h-8 w-24" />
          <Skeleton className="h-8 w-20" />
        </div>
      </div>
      <Skeleton className="h-[100px] w-full rounded-2xl" />
      <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_360px]">
        <div className="space-y-4">
          <Skeleton className="h-9 w-full max-w-md" />
          <Skeleton className="h-64 w-full rounded-2xl" />
          <Skeleton className="h-40 w-full rounded-2xl" />
        </div>
        <Skeleton className="h-96 w-full rounded-2xl" />
      </div>
    </div>
  );
}

function MetaItem({
  icon: Icon,
  children,
}: {
  icon: typeof Clock3;
  children: ReactNode;
}) {
  return (
    <span className="inline-flex items-center gap-1.5 text-[10px] text-muted-foreground">
      <Icon className="h-3 w-3" />
      {children}
    </span>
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
  canApprove,
  canRespond,
  canManage,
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
  canApprove: boolean;
  canRespond: boolean;
  canManage: boolean;
  approving: boolean;
  retrying: boolean;
  verifying: boolean;
  reverting: boolean;
  acknowledging: boolean;
}) {
  const terminal = ["resolved", "resurfaced", "rejected"].includes(incident.status);
  const acknowledged = incident.timeline.some(
    (event) => event.type === "incident.acknowledged",
  );
  const retryable =
    canRespond &&
    !incident.analysis_only &&
    !incident.pr_number &&
    !terminal &&
    ["disabled", "patch_invalid", "tests_failed", "fix_failed", "queue_failed"].includes(
      incident.fix_status ?? "",
    );
  const canVerify = canRespond && Boolean(incident.pr_number) && !terminal;
  const canRevert =
    canManage && incident.status === "resurfaced" && !incident.revert_pr_url;
  const canAcknowledge = canRespond && !terminal && !acknowledged;
  const hasPatch = Boolean(incident.patch_diff);

  return (
    <div className="space-y-4">
      <BackLink />
      <div className="flex flex-col gap-4 xl:flex-row xl:items-start xl:justify-between">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <SeverityBadge severity={incident.severity} />
            <StatusBadge status={incident.status} />
            {incident.analysis_only ? (
              <Badge variant="outline">Analysis only</Badge>
            ) : hasPatch ? (
              <Badge variant="ai">
                <Sparkles className="h-2.5 w-2.5" />
                AI draft
              </Badge>
            ) : null}
            <span className="text-[11px] text-muted-foreground">
              {incident.service}
              {incident.environment ? ` · ${incident.environment}` : ""}
            </span>
          </div>

          <h1 className="mt-2 break-words text-[25px] font-semibold leading-tight tracking-[-0.03em]">
            {incident.error_class || "Unknown error"}
            {incident.file_path ? (
              <>
                <span className="font-normal text-muted-foreground"> in </span>
                <span className="font-mono text-[17px] text-foreground/85">
                  {incident.file_path}
                  {incident.line_number ? `:${incident.line_number}` : ""}
                </span>
              </>
            ) : null}
          </h1>

          <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1.5">
            <MetaItem icon={Clock3}>
              Opened {formatRelative(incident.created_at)}
            </MetaItem>
            <MetaItem icon={FileCode2}>
              {incident.occurrences}{" "}
              {incident.occurrences === 1 ? "occurrence" : "occurrences"}
            </MetaItem>
            {incident.resolved_target_branch ? (
              <MetaItem icon={GitBranch}>
                <span className="font-mono">
                  {incident.resolved_target_branch}
                </span>
              </MetaItem>
            ) : null}
            <span className="font-mono text-[10px] text-muted-foreground/60">
              {incident.thread_id}
            </span>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {incident.approval_type === "remediation" && canApprove ? (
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
                Review Draft PR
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

          {canAcknowledge ? (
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

      {hasPatch ? (
        <div
          className={cn(
            "flex flex-wrap items-center gap-2 rounded-xl border border-ai/20 bg-ai/[0.055] px-3 py-2 text-[10px] text-muted-foreground shadow-[0_0_18px_-12px_hsl(var(--primary)/0.28)]",
          )}
        >
          <Sparkles className="h-3.5 w-3.5 text-ai" />
          <span className="font-medium text-foreground">AI-generated patch</span>
          <span>
            {incident.model_name ? `by ${incident.model_name}` : "by local Ollama"}
          </span>
          <span className="text-border">·</span>
          <span>Human review is required before merge.</span>
          {incident.pr_url ? (
            <a
              href={incident.pr_url}
              target="_blank"
              rel="noreferrer"
              className="ml-auto inline-flex items-center gap-1 text-primary hover:underline"
            >
              View PR
              <ExternalLink className="h-3 w-3" />
            </a>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}

export function IncidentDetailPage() {
  const { threadId } = useParams<{ threadId: string }>();
  const incident = useIncident(threadId);
  const principal = usePrincipal();
  const canApprove = canDecideApprovals(principal.data?.role);
  const canRespond = canRespondToIncidents(principal.data?.role);
  const canManage = canManageWorkspace(principal.data?.role);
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
      notifySuccess(approved ? "Incident approved." : "Incident rejected.");
    } catch (error) {
      notifyError(errorMessage(error));
      throw error;
    }
  }

  async function retryFix() {
    try {
      await retry.mutateAsync({ reason: "Retry requested from OpsFlow UI" });
      notifySuccess("Code fix queued. The worker will pick it up.");
    } catch (error) {
      notifyError(errorMessage(error));
    }
  }

  async function verifyIncident() {
    try {
      const result = await verify.mutateAsync({});
      if (result.status === "not_merged") {
        notifyInfo("The pull request is not merged yet.");
      } else if (result.status === "pending") {
        notifyInfo("Verification window is still open.");
      } else if (result.status === "missing_credentials") {
        notifyError(
          "Verification needs valid project AWS credentials. Update them in Projects.",
        );
      } else if (result.status === "inconclusive") {
        notifyInfo(
          "Verification was inconclusive. No auto-resolve was applied.",
        );
      } else {
        notifySuccess(`Verification: ${result.status.replaceAll("_", " ")}.`);
      }
    } catch (error) {
      notifyError(errorMessage(error));
    }
  }

  async function createRevert() {
    try {
      const result = await revert.mutateAsync({
        reason: "Manual revert requested from OpsFlow UI",
      });
      notifySuccess(
        result.status === "exists"
          ? "A Draft revert PR already exists."
          : "Draft revert PR created.",
      );
    } catch (error) {
      notifyError(errorMessage(error));
      throw error;
    }
  }

  async function acknowledgeIncident() {
    try {
      await acknowledge.mutateAsync({ reason: "Acknowledged from OpsFlow UI" });
      notifySuccess("Incident acknowledged.");
    } catch (error) {
      notifyError(errorMessage(error));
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
    <div className="animate-fade-in space-y-5">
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
        canApprove={canApprove}
        canRespond={canRespond}
        canManage={canManage}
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

      <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_360px]">
        <Tabs defaultValue="overview" className="min-w-0">
          <TabsList className="w-full justify-start overflow-x-auto">
            <TabsTrigger value="overview">Overview</TabsTrigger>
            <TabsTrigger value="patch">
              Patch
              {detail.patch_diff ? (
                <span className="ml-1 rounded-full bg-ai/15 px-1.5 py-0.5 text-[9px] text-ai">
                  AI
                </span>
              ) : null}
            </TabsTrigger>
            <TabsTrigger value="timeline">
              Timeline
              {detail.timeline.length > 0 ? (
                <span className="ml-1 rounded-full bg-surface px-1.5 py-0.5 font-mono text-[9px] text-muted-foreground">
                  {detail.timeline.length}
                </span>
              ) : null}
            </TabsTrigger>
            <TabsTrigger value="memory">Memory</TabsTrigger>
            <TabsTrigger value="verification">Verification</TabsTrigger>
          </TabsList>
          <TabsContent value="overview">
            <IncidentOverview incident={detail} />
          </TabsContent>
          <TabsContent value="patch">
            <IncidentPatch incident={detail} />
          </TabsContent>
          <TabsContent value="timeline">
            <Card className="p-5">
              <IncidentTimeline events={detail.timeline} />
            </Card>
          </TabsContent>
          <TabsContent value="memory">
            <IncidentMemory
              threadId={detail.thread_id}
              canRespond={canRespond}
            />
          </TabsContent>
          <TabsContent value="verification">
            <IncidentVerification incident={detail} />
          </TabsContent>
        </Tabs>

        <aside className="xl:sticky xl:top-20 xl:self-start">
          <div className="space-y-4">
            <IncidentRouting incident={detail} />
            <IncidentContext incident={detail} />
          </div>
        </aside>
      </div>

      {canApprove ? (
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
      ) : null}

      {canManage ? (
        <ConfirmDialog
          open={revertOpen}
          onOpenChange={setRevertOpen}
          title="Create a Draft revert PR?"
          description="OpsFlow will restore the fixed file to its pre-fix state and open a Draft PR for human review. It will not merge automatically."
          confirmLabel="Create revert PR"
          pending={revert.isPending}
          onConfirm={createRevert}
        />
      ) : null}
    </div>
  );
}
