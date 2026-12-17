import {
  ArrowUpRight,
  Clock3,
  ExternalLink,
  FileCode2,
  GitPullRequest,
  Hash,
  Layers3,
} from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";

import {
  FixStatusBadge,
  humanize,
  SeverityBadge,
  StatusBadge,
} from "@/components/incidents/badges";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
import { formatDateTime, formatRelative } from "@/lib/format";
import type { IncidentSummary } from "@/types/api";

type IncidentPreviewProps = {
  incident: IncidentSummary | null;
  onOpenChange: (open: boolean) => void;
};

function Row({
  icon: Icon,
  label,
  children,
}: {
  icon: typeof Hash;
  label: string;
  children: ReactNode;
}) {
  return (
    <div className="flex items-start gap-3 border-b border-border/50 py-3 last:border-0">
      <Icon className="mt-0.5 h-3.5 w-3.5 shrink-0 text-muted-foreground" />
      <div className="min-w-0 flex-1">
        <p className="text-[10px] font-medium uppercase tracking-[0.12em] text-muted-foreground/70">
          {label}
        </p>
        <div className="mt-1 text-[12px] leading-5">{children}</div>
      </div>
    </div>
  );
}

export function IncidentPreview({ incident, onOpenChange }: IncidentPreviewProps) {
  return (
    <Sheet open={Boolean(incident)} onOpenChange={onOpenChange}>
      <SheetContent>
        {incident ? (
          <>
            <SheetHeader>
              <div className="flex flex-wrap items-center gap-2">
                <SeverityBadge severity={incident.severity} />
                <StatusBadge status={incident.status} />
                <span className="text-[10px] text-muted-foreground">
                  {incident.thread_id}
                </span>
              </div>
              <SheetTitle className="mt-2 text-xl leading-7">
                {incident.error_class || "Unknown error"}
              </SheetTitle>
              <SheetDescription>
                {incident.error_message || "No error message recorded."}
              </SheetDescription>
            </SheetHeader>

            <div className="flex-1 px-6">
              <div className="rounded-xl border border-border/60 bg-surface/35 p-4">
                <div className="flex flex-wrap items-center gap-2">
                  <Badge variant="outline">
                    <Layers3 className="h-3 w-3" />
                    {incident.service}
                  </Badge>
                  {incident.environment ? (
                    <Badge variant="info">{incident.environment}</Badge>
                  ) : null}
                  <Badge variant="outline">{incident.tenant_id}</Badge>
                  <span className="ml-auto inline-flex items-center gap-1 text-[10px] text-muted-foreground">
                    <Clock3 className="h-3 w-3" />
                    {formatRelative(incident.last_seen ?? incident.created_at)}
                  </span>
                </div>
                <div className="mt-4 grid grid-cols-2 gap-3">
                  <div>
                    <p className="mono-label">Occurrences</p>
                    <p className="mt-1 font-mono text-lg font-semibold tabular-nums">
                      {incident.occurrences}
                    </p>
                  </div>
                  <div>
                    <p className="mono-label">Stage</p>
                    <p className="mt-1 text-[12px] font-medium capitalize">
                      {humanize(incident.stage)}
                    </p>
                  </div>
                  <div>
                    <p className="mono-label">Fix / CI</p>
                    <div className="mt-1">
                      <FixStatusBadge
                        status={incident.fix_status}
                        ciStatus={incident.ci_status}
                      />
                    </div>
                  </div>
                  <div>
                    <p className="mono-label">First seen</p>
                    <p className="mt-1 text-[11px] text-muted-foreground">
                      {formatDateTime(incident.first_seen)}
                    </p>
                  </div>
                </div>
              </div>

              <div className="mt-4">
                <Row icon={FileCode2} label="Location">
                  {incident.file_path ? (
                    <span className="font-mono text-[11px]">
                      {incident.file_path}
                      {incident.line_number ? `:${incident.line_number}` : ""}
                    </span>
                  ) : (
                    <span className="text-muted-foreground">Not recorded</span>
                  )}
                </Row>
                <Row icon={Hash} label="Commit">
                  {incident.commit_sha ? (
                    <span className="font-mono text-[11px]">
                      {incident.commit_sha.slice(0, 12)}
                    </span>
                  ) : (
                    <span className="text-muted-foreground">Not recorded</span>
                  )}
                </Row>
                <Row icon={GitPullRequest} label="Pull request">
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
                    <span className="text-muted-foreground">Not created</span>
                  )}
                </Row>
              </div>

              {incident.analysis_only ? (
                <p className="mt-4 rounded-lg border border-warning/20 bg-warning/10 px-3 py-2 text-[11px] leading-5 text-warning">
                  This incident is analysis-only. No code fetch, patch, or Draft PR
                  was attempted.
                </p>
              ) : null}
            </div>

            <div className="mt-auto border-t border-border/60 p-4">
              <Button asChild className="w-full">
                <Link to={`/incidents/${incident.thread_id}`}>
                  Open incident workspace
                  <ArrowUpRight className="h-3.5 w-3.5" />
                </Link>
              </Button>
            </div>
          </>
        ) : null}
      </SheetContent>
    </Sheet>
  );
}
