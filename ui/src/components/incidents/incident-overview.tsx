import { ExternalLink, FileCode2 } from "lucide-react";

import { CopyButton } from "@/components/copy-button";
import { EmptyState } from "@/components/empty-state";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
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
          <CardTitle>Error</CardTitle>
          <div className="flex items-center gap-1">
            {source ? (
              <a
                href={source}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-1 text-[11px] text-muted-foreground hover:text-foreground hover:underline"
              >
                View source
                <ExternalLink className="h-3 w-3" />
              </a>
            ) : null}
            <CopyButton value={incident.error_message || incident.error_class || ""} />
          </div>
        </CardHeader>
        <CardContent>
          <p className="font-mono text-sm">
            {incident.error_class || "Unknown error"}
          </p>
          <p className="mt-1 text-xs leading-5 text-muted-foreground">
            {incident.error_message || "No error message was recorded."}
          </p>
          {incident.file_path ? (
            <p className="mt-3 inline-flex items-center gap-1.5 rounded-md border bg-muted/30 px-2 py-1 font-mono text-[11px]">
              <FileCode2 className="h-3 w-3 text-muted-foreground" />
              {incident.file_path}
              {incident.line_number ? `:${incident.line_number}` : ""}
            </p>
          ) : null}
        </CardContent>
      </Card>

      <Card>
        <CardHeader className="flex-row items-center justify-between space-y-0">
          <CardTitle>Stack trace</CardTitle>
          {incident.stack_trace ? (
            <CopyButton value={incident.stack_trace} label="Copy stack trace" />
          ) : null}
        </CardHeader>
        <CardContent>
          {incident.stack_trace ? (
            <pre className="max-h-[460px] overflow-auto whitespace-pre-wrap break-words rounded-md border bg-muted/30 p-3 font-mono text-[11px] leading-5">
              {incident.stack_trace}
            </pre>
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
        <p className="rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-[11px] text-amber-800">
          This incident is analysis-only. No code retrieval, patch generation, or
          Draft PR was attempted.
        </p>
      ) : null}
    </div>
  );
}
