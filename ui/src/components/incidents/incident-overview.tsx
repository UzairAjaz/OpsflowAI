import { ExternalLink, FileCode2, TerminalSquare } from "lucide-react";

import { CopyButton } from "@/components/copy-button";
import { EmptyState } from "@/components/empty-state";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { formatDateTime } from "@/lib/format";
import type { IncidentDetail } from "@/types/api";

function sourceUrl(incident: IncidentDetail): string | null {
  const repo = incident.project?.repo_url;
  if (!repo || !incident.commit_sha || !incident.file_path) return null;
  const line = incident.line_number ? `#L${incident.line_number}` : "";
  return `${repo}/blob/${incident.commit_sha}/${incident.file_path}${line}`;
}

export function IncidentOverview({ incident }: { incident: IncidentDetail }) {
  const source = sourceUrl(incident);

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader className="flex-row items-start justify-between space-y-0">
          <div>
            <CardTitle>Error summary</CardTitle>
            <p className="mt-1 text-[11px] text-muted-foreground">
              Normalized from the original CloudWatch event
            </p>
          </div>
          <div className="flex items-center gap-1">
            {source ? (
              <a
                href={source}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-1 text-[11px] text-muted-foreground transition-colors hover:text-foreground hover:underline"
              >
                View source
                <ExternalLink className="h-3 w-3" />
              </a>
            ) : null}
            <CopyButton value={incident.error_message || incident.error_class || ""} />
          </div>
        </CardHeader>
        <CardContent>
          <div className="rounded-xl border border-border/60 bg-surface/35 p-4">
            <p className="font-mono text-[13px] font-medium text-critical">
              {incident.error_class || "Unknown error"}
            </p>
            <p className="mt-2 whitespace-pre-wrap break-words text-[12px] leading-6 text-muted-foreground">
              {incident.error_message || "No error message was recorded."}
            </p>
            {incident.file_path ? (
              <div className="mt-4 flex flex-wrap items-center gap-2">
                <span className="inline-flex items-center gap-1.5 rounded-lg border border-border/70 bg-card/70 px-2 py-1 font-mono text-[10px]">
                  <FileCode2 className="h-3 w-3 text-muted-foreground" />
                  {incident.file_path}
                  {incident.line_number ? `:${incident.line_number}` : ""}
                </span>
                <span className="text-[10px] text-muted-foreground">
                  First seen {formatDateTime(incident.first_seen)}
                </span>
              </div>
            ) : null}
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardHeader className="flex-row items-center justify-between space-y-0">
          <div>
            <CardTitle className="flex items-center gap-2">
              <TerminalSquare className="h-3.5 w-3.5 text-muted-foreground" />
              Stack trace
            </CardTitle>
            <p className="mt-1 text-[11px] text-muted-foreground">
              Captured stack trace from the deployed commit
            </p>
          </div>
          {incident.stack_trace ? (
            <CopyButton value={incident.stack_trace} label="Copy stack trace" />
          ) : null}
        </CardHeader>
        <CardContent>
          {incident.stack_trace ? (
            <div className="overflow-hidden rounded-xl border border-border/60 bg-background">
              <div className="flex items-center gap-1.5 border-b border-border/50 px-3 py-2">
                <span className="h-2 w-2 rounded-full bg-critical/70" />
                <span className="h-2 w-2 rounded-full bg-warning/70" />
                <span className="h-2 w-2 rounded-full bg-success/70" />
                <span className="ml-2 font-mono text-[9px] text-muted-foreground">
                  traceback
                </span>
              </div>
              <pre className="scrollbar-thin max-h-[460px] overflow-auto whitespace-pre-wrap break-words p-4 font-mono text-[11px] leading-5 text-foreground/85">
                {incident.stack_trace}
              </pre>
            </div>
          ) : (
            <EmptyState
              icon={FileCode2}
              title="No stack trace"
              description="This alert did not include a stack trace. The analysis is limited to the log message."
            />
          )}
        </CardContent>
      </Card>

      {incident.analysis_only ? (
        <p className="rounded-xl border border-warning/20 bg-warning/10 px-3 py-2 text-[11px] leading-5 text-warning">
          This incident is analysis-only. No code retrieval, patch generation, or
          Draft PR was attempted.
        </p>
      ) : null}
    </div>
  );
}
