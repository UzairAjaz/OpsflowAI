import {
  AlertTriangle,
  CheckCircle2,
  ExternalLink,
  GitPullRequest,
  KeyRound,
  RotateCcw,
  ShieldCheck,
  Timer,
} from "lucide-react";
import type { ReactNode } from "react";

import { CopyButton } from "@/components/copy-button";
import { EmptyState } from "@/components/empty-state";
import { humanize, StatusBadge } from "@/components/incidents/badges";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { formatDateTime } from "@/lib/format";
import type { IncidentDetail } from "@/types/api";

function Row({
  label,
  children,
}: {
  label: string;
  children: ReactNode;
}) {
  return (
    <div className="flex items-start justify-between gap-4 border-b border-border/50 py-3 last:border-0">
      <span className="shrink-0 text-[10px] text-muted-foreground">{label}</span>
      <div className="min-w-0 text-right text-[11px]">{children}</div>
    </div>
  );
}

export function IncidentVerification({ incident }: { incident: IncidentDetail }) {
  if (!incident.pr_number) {
    return (
      <Card className="p-5">
        <EmptyState
          icon={GitPullRequest}
          title="No pull request yet"
          description="Post-merge verification starts after OpsFlow opens a Draft PR and a reviewer merges it."
        />
      </Card>
    );
  }

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader className="flex-row items-start justify-between space-y-0">
          <div>
            <CardTitle className="flex items-center gap-2">
              <ShieldCheck className="h-3.5 w-3.5 text-muted-foreground" />
              Post-merge verification
            </CardTitle>
            <p className="mt-1 text-[11px] text-muted-foreground">
              Watches the original fingerprint after merge for the configured window.
            </p>
          </div>
          <StatusBadge status={incident.status} />
        </CardHeader>
        <CardContent>
          <div className="grid gap-3 sm:grid-cols-3">
            <div className="rounded-xl border border-border/60 bg-surface/30 p-3">
              <p className="mono-label">Verification</p>
              <div className="mt-2">
                <Badge
                  variant={
                    incident.verification_status === "verified"
                      ? "success"
                      : incident.verification_status === "resurfaced" ||
                          incident.verification_status === "missing_credentials"
                        ? "danger"
                        : "warning"
                  }
                >
                  {humanize(incident.verification_status || "not started")}
                </Badge>
              </div>
            </div>
            <div className="rounded-xl border border-border/60 bg-surface/30 p-3">
              <p className="mono-label">Window ends</p>
              <p className="mt-2 text-[11px]">
                {formatDateTime(incident.verification_deadline)}
              </p>
            </div>
            <div className="rounded-xl border border-border/60 bg-surface/30 p-3">
              <p className="mono-label">Merge commit</p>
              <p className="mt-2 font-mono text-[10px]">
                {incident.merge_commit_sha
                  ? incident.merge_commit_sha.slice(0, 10)
                  : "—"}
              </p>
            </div>
          </div>

          <div className="mt-4 rounded-xl border border-border/60 bg-surface/25 px-3">
            <Row label="Pull request">
              {incident.pr_url ? (
                <a
                  href={incident.pr_url}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1 text-primary hover:underline"
                >
                  #{incident.pr_number}
                  <ExternalLink className="h-3 w-3" />
                </a>
              ) : (
                `#${incident.pr_number}`
              )}
              {incident.pr_state ? (
                <Badge variant="outline" className="ml-2">
                  {humanize(incident.pr_state)}
                </Badge>
              ) : null}
            </Row>
            <Row label="Merged">
              {incident.merged_at ? formatDateTime(incident.merged_at) : "Not merged yet"}
            </Row>
            <Row label="Window started">
              {formatDateTime(incident.verification_started_at)}
            </Row>
            <Row label="Fingerprint">
              {incident.error_fingerprint ? (
                <div className="flex items-center justify-end gap-1">
                  <span className="max-w-[220px] truncate font-mono text-[10px]">
                    {incident.error_fingerprint}
                  </span>
                  <CopyButton
                    value={incident.error_fingerprint}
                    label="Copy fingerprint"
                  />
                </div>
              ) : (
                "—"
              )}
            </Row>
            <Row label="Revert PR">
              {incident.revert_pr_url ? (
                <a
                  href={incident.revert_pr_url}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1 text-critical hover:underline"
                >
                  #{incident.revert_pr_number}
                  <ExternalLink className="h-3 w-3" />
                </a>
              ) : (
                "Not created"
              )}
            </Row>
          </div>
        </CardContent>
      </Card>

      {!incident.merged_at ? (
        <div className="flex items-start gap-2 rounded-xl border border-warning/20 bg-warning/10 px-3 py-2.5 text-[11px] leading-5 text-warning">
          <Timer className="mt-0.5 h-3.5 w-3.5 shrink-0" />
          <p>
            The PR is still open. Verification begins after the Draft PR is
            reviewed and merged on GitHub.
          </p>
        </div>
      ) : null}

      {incident.status === "resolved" ? (
        <div className="flex items-start gap-2 rounded-xl border border-success/20 bg-success/10 px-3 py-2.5 text-[11px] leading-5 text-success">
          <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0" />
          <p>
            No matching error fingerprint appeared during the verification window.
            This incident is resolved.
          </p>
        </div>
      ) : null}

      {incident.status === "resurfaced" ? (
        <div className="flex items-start gap-2 rounded-xl border border-critical/20 bg-critical/10 px-3 py-2.5 text-[11px] leading-5 text-critical">
          <RotateCcw className="mt-0.5 h-3.5 w-3.5 shrink-0" />
          <p>
            The original error fingerprint reappeared during verification.{" "}
            {incident.revert_pr_url
              ? "A Draft revert PR has been opened."
              : "A Draft revert PR should be opened next."}
          </p>
        </div>
      ) : null}

      {incident.verification_status === "missing_credentials" ? (
        <div className="flex items-start gap-2 rounded-xl border border-critical/20 bg-critical/10 px-3 py-2.5 text-[11px] leading-5 text-critical">
          <KeyRound className="mt-0.5 h-3.5 w-3.5 shrink-0" />
          <p>
            Verification could not run because this project has no valid AWS
            credentials. Add or revalidate credentials in Projects, then run
            verification again.
          </p>
        </div>
      ) : null}

      {incident.verification_status === "inconclusive" ? (
        <div className="flex items-start gap-2 rounded-xl border border-warning/20 bg-warning/10 px-3 py-2.5 text-[11px] leading-5 text-warning">
          <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
          <p>
            Verification was inconclusive: CloudWatch logs did not contain a
            parseable record matching this incident&apos;s fingerprint. No
            auto-resolve was applied; review the logs and run verification
            again.
          </p>
        </div>
      ) : null}
    </div>
  );
}
