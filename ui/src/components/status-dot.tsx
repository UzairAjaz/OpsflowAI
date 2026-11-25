import { cn } from "@/lib/utils";

const statusStyles: Record<string, string> = {
  ok: "bg-emerald-500",
  degraded: "bg-amber-500",
  down: "bg-red-500",
  unknown: "bg-zinc-400",
};

const statusLabels: Record<string, string> = {
  ok: "Operational",
  degraded: "Degraded",
  down: "Down",
  unknown: "Unknown",
};

type StatusDotProps = {
  status: string;
  showLabel?: boolean;
  className?: string;
};

export function StatusDot({ status, showLabel = false, className }: StatusDotProps) {
  const normalized = status in statusStyles ? status : "unknown";
  return (
    <span className={cn("inline-flex items-center gap-1.5", className)}>
      <span
        className={cn("h-1.5 w-1.5 rounded-full", statusStyles[normalized])}
        aria-hidden
      />
      {showLabel ? (
        <span className="text-xs text-muted-foreground">
          {statusLabels[normalized]}
        </span>
      ) : null}
    </span>
  );
}

export { statusLabels };
