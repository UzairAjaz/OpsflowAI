import { ExternalLink } from "lucide-react";
import type { ReactNode } from "react";

import { CopyButton } from "@/components/copy-button";
import {
  FixStatusBadge,
  humanize,
} from "@/components/incidents/badges";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { formatDateTime } from "@/lib/format";
import type { IncidentDetail } from "@/types/api";

function ContextRow({
  label,
  children,
}: {
  label: string;
  children: ReactNode;
}) {
  return (
    <div className="flex items-start justify-between gap-3 border-b py-2.5 first:pt-0 last:border-0 last:pb-0">
      <span className="shrink-0 text-[10px] font-medium uppercase tracking-wide text-muted-foreground">
        {label}
      </span>
      <div className="min-w-0 text-right text-[11px]">{children}</div>
    </div>
  );
}

function CopyableValue({ value }: { value: string | null }) {
  if (!value) return <span className="text-muted-foreground">—</span>;
  return (
    <div className="flex items-center justify-end gap-1">
      <span className="max-w-[190px] truncate font-mono text-[10px]" title={value}>
        {value}
      </span>
      <CopyButton value={value} label={`Copy ${value}`} />
    </div>
  );
}

export function IncidentContext({ incident }: { incident: IncidentDetail }) {
  const project = incident.project;
  const commitUrl =
    project?.repo_url && incident.commit_sha
      ? `${project.repo_url}/commit/${incident.commit_sha}`
      : null;
  const fileUrl =
    project?.repo_url && incident.commit_sha && incident.file_path
      ? `${project.repo_url}/blob/${incident.commit_sha}/${incident.file_path}${
          incident.line_number ? `#L${incident.line_number}` : ""
        }`
      : null;

  return (
    <Card>
      <CardHeader>
        <CardTitle>Context</CardTitle>
      </CardHeader>
      <CardContent>
        <ContextRow label="Project">
          <div className="font-medium">{incident.service}</div>
          <div className="mt-0.5 text-muted-foreground">{incident.tenant_id}</div>
        </ContextRow>

        {project?.repo_full_name ? (
          <ContextRow label="Repository">
            {project.repo_url ? (
              <a
                href={project.repo_url}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-1 hover:underline"
              >
                {project.repo_full_name}
                <ExternalLink className="h-3 w-3 text-muted-foreground" />
              </a>
            ) : (
              project.repo_full_name
            )}
          </ContextRow>
        ) : null}

        {project?.base_branch ? (
          <ContextRow label="Branch">
            <span className="font-mono">{project.base_branch}</span>
          </ContextRow>
        ) : null}

        <ContextRow label="Occurrences">
          <span className="tabular-nums">{incident.occurrences}</span>
        </ContextRow>
        <ContextRow label="First seen">
          {formatDateTime(incident.first_seen)}
        </ContextRow>
        <ContextRow label="Last seen">
          {formatDateTime(incident.last_seen)}
        </ContextRow>

        <ContextRow label="Commit">
          {incident.commit_sha ? (
            commitUrl ? (
              <a
                href={commitUrl}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-1 font-mono text-[10px] hover:underline"
              >
                {incident.commit_sha.slice(0, 10)}
                <ExternalLink className="h-3 w-3 text-muted-foreground" />
              </a>
            ) : (
              <span className="font-mono text-[10px]">
                {incident.commit_sha.slice(0, 10)}
              </span>
            )
          ) : (
            <span className="text-muted-foreground">—</span>
          )}
        </ContextRow>

        <ContextRow label="File">
          {incident.file_path ? (
            fileUrl ? (
              <a
                href={fileUrl}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-1 font-mono text-[10px] hover:underline"
              >
                {incident.file_path}
                {incident.line_number ? `:${incident.line_number}` : ""}
                <ExternalLink className="h-3 w-3 text-muted-foreground" />
              </a>
            ) : (
              <span className="font-mono text-[10px]">
                {incident.file_path}
                {incident.line_number ? `:${incident.line_number}` : ""}
              </span>
            )
          ) : (
            <span className="text-muted-foreground">—</span>
          )}
        </ContextRow>

        <ContextRow label="Fingerprint">
          <CopyableValue value={incident.error_fingerprint} />
        </ContextRow>
        <ContextRow label="Request">
          <CopyableValue value={incident.request_id} />
        </ContextRow>
        <ContextRow label="Trace">
          <CopyableValue value={incident.trace_id} />
        </ContextRow>

        {incident.pr_number ? (
          <ContextRow label="Pull request">
            <div className="flex flex-wrap items-center justify-end gap-1.5">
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
                <Badge variant="outline">{humanize(incident.pr_state)}</Badge>
              ) : null}
            </div>
          </ContextRow>
        ) : null}

        {incident.ci_status ? (
          <ContextRow label="CI">
            <Badge
              variant={
                incident.ci_status === "passed"
                  ? "success"
                  : incident.ci_status === "failed"
                    ? "danger"
                    : "warning"
              }
            >
              {humanize(incident.ci_status)}
            </Badge>
          </ContextRow>
        ) : null}

        {incident.fix_status ? (
          <ContextRow label="Fix">
            <FixStatusBadge
              status={incident.fix_status}
              ciStatus={null}
            />
          </ContextRow>
        ) : null}

        {incident.model_name ? (
          <ContextRow label="Model">
            <span className="font-mono text-[10px]">{incident.model_name}</span>
          </ContextRow>
        ) : null}

        {incident.log_group ? (
          <ContextRow label="Log group">
            <span className="block max-w-[190px] truncate font-mono text-[10px]" title={incident.log_group}>
              {incident.log_group}
            </span>
          </ContextRow>
        ) : null}

        {incident.log_stream ? (
          <ContextRow label="Log stream">
            <span className="block max-w-[190px] truncate font-mono text-[10px]" title={incident.log_stream}>
              {incident.log_stream}
            </span>
          </ContextRow>
        ) : null}
      </CardContent>
    </Card>
  );
}
