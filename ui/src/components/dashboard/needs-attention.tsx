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
  count: number;
  href: string;
  icon: typeof Inbox;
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
          <CardTitle>Needs attention</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          {Array.from({ length: 3 }).map((_, index) => (
            <Skeleton key={index} className="h-10 w-full" />
          ))}
        </CardContent>
      </Card>
    );
  }

  if (projectCount === 0) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Needs attention</CardTitle>
        </CardHeader>
        <CardContent>
          <div className="flex flex-col items-start gap-2 rounded-md border border-dashed p-4">
            <Layers className="h-4 w-4 text-muted-foreground" />
            <p className="text-sm font-medium">No projects configured</p>
            <p className="text-xs leading-5 text-muted-foreground">
              Add your first project profile to start receiving incidents.
            </p>
            <Link
              to="/settings"
              className="mt-1 inline-flex items-center gap-1 text-xs font-medium text-foreground underline-offset-4 hover:underline"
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
      label: "Awaiting approval",
      count: summary?.awaiting_approval ?? 0,
      href: "/approvals",
      icon: Inbox,
    },
    {
      label: "Draft PRs to review",
      count: summary?.awaiting_review ?? 0,
      href: "/approvals",
      icon: ShieldAlert,
    },
    {
      label: "DLQ messages",
      count: summary?.dlq_depth ?? 0,
      href: "/dashboard",
      icon: Layers,
    },
  ];
  const total = rows.reduce((sum, row) => sum + row.count, 0);

  return (
    <Card className="flex h-full flex-col">
      <CardHeader>
        <CardTitle>Needs attention</CardTitle>
      </CardHeader>
      <CardContent className="flex-1">
        {total === 0 ? (
          <div className="flex h-full min-h-[190px] flex-col items-center justify-center rounded-md border border-dashed px-4 text-center">
            <CheckCircle2 className="h-4 w-4 text-emerald-600" />
            <p className="mt-2 text-sm font-medium">Nothing needs attention</p>
            <p className="mt-1 text-xs text-muted-foreground">
              The queue is clear.
            </p>
          </div>
        ) : (
          <div className="divide-y rounded-md border">
            {rows.map((row) => (
              <Link
                key={row.label}
                to={row.href}
                className="flex items-center justify-between gap-3 px-3 py-3 transition-colors hover:bg-muted/40"
              >
                <div className="flex items-center gap-2.5">
                  <row.icon className="h-3.5 w-3.5 text-muted-foreground" />
                  <span className="text-xs">{row.label}</span>
                </div>
                <Badge variant={row.count > 0 ? "warning" : "outline"}>
                  {row.count}
                </Badge>
              </Link>
            ))}
          </div>
        )}
      </CardContent>
    </Card>
  );
}
