import {
  ArrowUpRight,
  CheckCircle2,
  Inbox,
  Layers,
  ShieldAlert,
} from "lucide-react";
import { Link } from "react-router-dom";

import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import type { DashboardSummary } from "@/types/api";

type NeedsAttentionProps = {
  summary: DashboardSummary | undefined;
  projectCount: number;
  loading?: boolean;
};

type Row = {
  label: string;
  description: string;
  count: number;
  href: string;
  icon: typeof Inbox;
  tone: "warning" | "info" | "critical";
};

export function NeedsAttention({
  summary,
  projectCount,
  loading = false,
}: NeedsAttentionProps) {
  if (loading) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Action queue</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          {Array.from({ length: 3 }).map((_, index) => (
            <Skeleton key={index} className="h-14 w-full" />
          ))}
        </CardContent>
      </Card>
    );
  }

  if (projectCount === 0) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Action queue</CardTitle>
        </CardHeader>
        <CardContent>
          <div className="flex flex-col items-start gap-2 rounded-xl border border-dashed border-border/80 p-4">
            <Layers className="h-4 w-4 text-muted-foreground" />
            <p className="text-sm font-medium">No projects configured</p>
            <p className="text-xs leading-5 text-muted-foreground">
              Add your first project profile to start receiving incidents.
            </p>
            <Link
              to="/projects"
              className="mt-1 inline-flex items-center gap-1 text-xs font-medium text-primary underline-offset-4 hover:underline"
            >
              Add project
              <ArrowUpRight className="h-3 w-3" />
            </Link>
          </div>
        </CardContent>
      </Card>
    );
  }

  const rows: Row[] = [
    {
      label: "Remediation approvals",
      description: "Waiting for a human decision",
      count: summary?.awaiting_approval ?? 0,
      href: "/approvals",
      icon: Inbox,
      tone: "warning",
    },
    {
      label: "Draft PRs to review",
      description: "AI fixes ready for review",
      count: summary?.awaiting_review ?? 0,
      href: "/approvals",
      icon: ShieldAlert,
      tone: "info",
    },
    {
      label: "DLQ messages",
      description: "Failed SQS deliveries",
      count: summary?.dlq_depth ?? 0,
      href: "/settings",
      icon: Layers,
      tone: "critical",
    },
  ];
  const total = rows.reduce((sum, row) => sum + row.count, 0);

  return (
    <Card className="flex h-full flex-col">
      <CardHeader className="flex-row items-center justify-between space-y-0">
        <div>
          <CardTitle>Action queue</CardTitle>
          <p className="mt-1 text-[11px] text-muted-foreground">
            {total === 0
              ? "Nothing waiting right now"
              : `${total} item${total === 1 ? "" : "s"} need a human`}
          </p>
        </div>
        <Badge variant={total > 0 ? "warning" : "success"}>
          {total > 0 ? "Action needed" : "Clear"}
        </Badge>
      </CardHeader>
      <CardContent className="flex-1">
        {total === 0 ? (
          <div className="flex h-full min-h-[200px] flex-col items-center justify-center rounded-xl border border-dashed border-border/70 px-4 text-center">
            <CheckCircle2 className="h-5 w-5 text-success" />
            <p className="mt-2 text-sm font-medium">Queue clear</p>
            <p className="mt-1 text-xs text-muted-foreground">
              No approvals or Draft PRs are waiting.
            </p>
          </div>
        ) : (
          <div className="space-y-2">
            {rows.map((row) => {
              const Icon = row.icon;
              return (
                <Link
                  key={row.label}
                  to={row.href}
                  className="group flex items-center gap-3 rounded-xl border border-border/60 bg-surface/30 px-3 py-3 transition-colors hover:border-border hover:bg-accent/35"
                >
                  <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-border/60 bg-card text-muted-foreground">
                    <Icon className="h-3.5 w-3.5" />
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-[12px] font-medium">
                      {row.label}
                    </span>
                    <span className="mt-0.5 block truncate text-[10px] text-muted-foreground">
                      {row.description}
                    </span>
                  </span>
                  <span className="flex items-center gap-2">
                    <span className="font-mono text-sm font-semibold tabular-nums">
                      {row.count}
                    </span>
                    <ArrowUpRight className="h-3 w-3 text-muted-foreground/50 transition-colors group-hover:text-foreground" />
                  </span>
                </Link>
              );
            })}
          </div>
        )}
      </CardContent>
    </Card>
  );
}
