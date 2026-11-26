import { ExternalLink, GitPullRequest, RotateCcw } from "lucide-react";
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
    <div className="flex items-start justify-between gap-4 border-b py-2.5 last:border-0">
      <span className="shrink-0 text-[11px] text-muted-foreground">{label}</span>
      <div className="min-w-0 text-right text-xs">{children}</div>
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
        <CardHeader className="flex-row items-center justify-between space-y-0">
          <CardTitle>Post-merge verification</CardTitle>
          <StatusBadge status={incident.status} />
        </CardHeader>
        <CardContent>
          <Row label="Pull request">
            {incident.pr_url ? (
              <a
                href={incident.pr_url}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-1 hover:underline"
              >
                #{incident.pr_number}
                <ExternalLink className="h-3 w-3 text-muted-foreground" />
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
          <Row label="Merge commit">
            {incident.merge_commit_sha ? (
              <span className="font-mono text-[11px]">
                {incident.merge_commit_sha.slice(0, 10)}
              </span>
            ) : (
              "—"
            )}
          </Row>
          <Row label="Verification">
            <Badge variant={incident.verification_status === "verified" ? "success" : incident.verification_status === "regressed" ? "danger" : "warning"}>
              {humanize(incident.verification_status || "not started")}
            </Badge>
          </Row>
          <Row label="Window started">
            {formatDateTime(incident.verification_started_at)}
          </Row>
          <Row label="Deadline">
            {formatDateTime(incident.verification_deadline)}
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
                className="inline-flex items-center gap-1 text-red-700 hover:underline"
              >
                #{incident.revert_pr_number}
                <ExternalLink className="h-3 w-3" />
              </a>
            ) : (
              "Not created"
            )}
          </Row>
        </CardContent>
      </Card>

      {!incident.merged_at ? (
        <p className="rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-[11px] text-amber-800">
          The PR is still open. Verification begins after the Draft PR is reviewed
          and merged on GitHub.
        </p>
      ) : null}

      {incident.status === "resolved" ? (
        <p className="rounded-md border border-emerald-200 bg-emerald-50 px-3 py-2 text-[11px] text-emerald-800">
          No matching error fingerprint appeared during the verification window.
          This incident is resolved.
        </p>
      ) : null}

      {incident.status === "regressed" ? (
        <div className="flex items-start gap-2 rounded-md border border-red-200 bg-red-50 px-3 py-2 text-[11px] text-red-800">
          <RotateCcw className="mt-0.5 h-3.5 w-3.5 shrink-0" />
          <p>
            The original error fingerprint reappeared during verification.{" "}
            {incident.revert_pr_url
              ? "A Draft revert PR has been opened."
              : "A Draft revert PR should be opened next."}
          </p>
        </div>
      ) : null}
    </div>
  );
}
