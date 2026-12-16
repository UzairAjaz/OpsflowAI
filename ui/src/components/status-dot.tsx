import { cn } from "@/lib/utils";

const statusStyles: Record<string, string> = {
  ok: "bg-success",
  degraded: "bg-warning",
  down: "bg-critical",
  unknown: "bg-muted-foreground/60",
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
        className={cn(
          "h-1.5 w-1.5 rounded-full shadow-[0_0_8px_currentColor]",
          statusStyles[normalized],
        )}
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
