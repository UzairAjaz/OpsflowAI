import { ArrowDownRight, ArrowUpRight, type LucideIcon } from "lucide-react";

import { Card } from "@/components/ui/card";
import { MetricCardSkeleton } from "@/components/ui/skeletons";
import { cn } from "@/lib/utils";

type MetricCardProps = {
  label: string;
  value: number | null;
  hint: string;
  icon: LucideIcon;
  loading?: boolean;
  accent?: "neutral" | "positive" | "negative" | "ai";
  trend?: number[];
  delta?: number | null;
  className?: string;
};

const accentStyles = {
  neutral: {
    icon: "border-border/70 bg-surface/70 text-muted-foreground",
    spark: "text-info",
    glow: "from-info/30",
  },
  positive: {
    icon: "border-success/20 bg-success/10 text-success",
    spark: "text-success",
    glow: "from-success/30",
  },
  negative: {
    icon: "border-critical/20 bg-critical/10 text-critical",
    spark: "text-critical",
    glow: "from-critical/30",
  },
  ai: {
    icon: "border-ai/20 bg-ai/10 text-ai shadow-[0_0_16px_hsl(var(--primary)/0.12)]",
    spark: "text-ai",
    glow: "from-ai/30",
  },
} as const;

function Sparkline({ values, className }: { values: number[]; className?: string }) {
  if (values.length < 2) return null;
  const width = 76;
  const height = 26;
  const max = Math.max(...values);
  const min = Math.min(...values);
  const range = max - min || 1;
  const points = values
    .map((value, index) => {
      const x = (index / (values.length - 1)) * width;
      const y = height - ((value - min) / range) * (height - 4) - 2;
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    })
    .join(" ");

  return (
    <svg
      width={width}
      height={height}
      viewBox={`0 0 ${width} ${height}`}
      className={cn("shrink-0", className)}
      aria-hidden
    >
      <polyline
        points={points}
        fill="none"
        stroke="currentColor"
        strokeWidth="1.5"
        strokeLinecap="round"
        strokeLinejoin="round"
        vectorEffect="non-scaling-stroke"
      />
    </svg>
  );
}

function deltaIsGood(delta: number, accent: MetricCardProps["accent"]): boolean {
  if (accent === "positive") return delta >= 0;
  return delta <= 0;
}

export function MetricCard({
  label,
  value,
  hint,
  icon: Icon,
  loading = false,
  accent = "neutral",
  trend,
  delta,
  className,
}: MetricCardProps) {
  if (loading) return <MetricCardSkeleton />;

  const deltaValue = delta ?? 0;
  const showDelta = deltaValue !== 0;
  const deltaGood = showDelta && deltaIsGood(deltaValue, accent);
  const DeltaIcon = deltaValue > 0 ? ArrowUpRight : ArrowDownRight;
  const tone = accentStyles[accent];

  return (
    <Card
      className={cn(
        "group relative overflow-hidden p-5 transition-colors duration-150 hover:border-border",
        className,
      )}
    >
      <div
        className={cn(
          "pointer-events-none absolute -right-8 -top-10 h-28 w-28 rounded-full bg-gradient-to-b to-transparent opacity-60 blur-2xl",
          tone.glow,
        )}
        aria-hidden
      />
      <div className="relative flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="mono-label">{label}</p>
          <p className="metric-value mt-2">{value ?? 0}</p>
        </div>
        <div
          className={cn(
            "flex h-9 w-9 shrink-0 items-center justify-center rounded-xl border",
            tone.icon,
          )}
        >
          <Icon className="h-4 w-4" />
        </div>
      </div>

      <div className="relative mt-5 flex items-end justify-between gap-3">
        <div className="min-w-0">
          {showDelta ? (
            <span
              className={cn(
                "inline-flex items-center gap-0.5 text-[11px] font-medium tabular-nums",
                deltaGood ? "text-success" : "text-critical",
              )}
              title="Change across the last 7 days"
            >
              <DeltaIcon className="h-3 w-3" />
              {Math.abs(deltaValue)}
            </span>
          ) : null}
          <p
            className={cn(
              "text-[11px] leading-4 text-muted-foreground",
              showDelta && "mt-0.5",
            )}
          >
            {hint}
          </p>
        </div>
        {trend && trend.length > 1 ? (
          <Sparkline values={trend} className={tone.spark} />
        ) : null}
      </div>
    </Card>
  );
}
