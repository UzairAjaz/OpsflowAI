import type { LucideIcon } from "lucide-react";

import { Card } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";

type MetricCardProps = {
  label: string;
  value: number | null;
  hint: string;
  icon: LucideIcon;
  loading?: boolean;
  accent?: "neutral" | "positive" | "negative";
};

const accentStyles = {
  neutral: "text-muted-foreground",
  positive: "text-emerald-600",
  negative: "text-red-600",
};

export function MetricCard({
  label,
  value,
  hint,
  icon: Icon,
  loading = false,
  accent = "neutral",
}: MetricCardProps) {
  return (
    <Card className="p-5">
      <div className="flex items-start justify-between">
        <div>
          <p className="text-xs font-medium text-muted-foreground">{label}</p>
          {loading ? (
            <Skeleton className="mt-3 h-8 w-16" />
          ) : (
            <p className="mt-2 text-3xl font-semibold tracking-tight tabular-nums">
              {value ?? 0}
            </p>
          )}
        </div>
        <div className="flex h-8 w-8 items-center justify-center rounded-md border bg-muted/30">
          <Icon className={cn("h-4 w-4", accentStyles[accent])} />
        </div>
      </div>
      <p className="mt-3 text-[11px] text-muted-foreground">{hint}</p>
    </Card>
  );
}
