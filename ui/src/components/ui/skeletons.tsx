import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";

const defaultWidths = [
  "w-16",
  "w-24",
  "w-full max-w-[260px]",
  "w-28",
  "w-16",
  "w-20",
  "w-16",
  "w-10",
  "w-12",
];

type TableSkeletonProps = {
  rows?: number;
  columns?: number;
  className?: string;
  showHeader?: boolean;
};

export function TableSkeleton({
  rows = 6,
  columns = 7,
  className,
  showHeader = true,
}: TableSkeletonProps) {
  return (
    <div className={cn("w-full", className)} aria-hidden>
      {showHeader ? (
        <div className="flex h-9 items-center gap-8 border-b border-border/60 bg-surface/40 px-4">
          {Array.from({ length: columns }).map((_, index) => (
            <Skeleton
              key={index}
              className={cn("h-2.5", defaultWidths[index % defaultWidths.length])}
            />
          ))}
        </div>
      ) : null}
      {Array.from({ length: rows }).map((_, rowIndex) => (
        <div
          key={rowIndex}
          className="flex items-center gap-8 border-b border-border/50 px-4 py-3.5 last:border-0"
        >
          {Array.from({ length: columns }).map((_, columnIndex) => (
            <div
              key={columnIndex}
              className={cn(
                "min-w-0",
                columnIndex === 2 ? "flex-1" : "shrink-0",
              )}
            >
              <Skeleton
                className={cn(
                  "h-3",
                  defaultWidths[columnIndex % defaultWidths.length],
                  columnIndex === 2 && "w-full max-w-[300px]",
                )}
              />
              {columnIndex === 0 || columnIndex === 2 ? (
                <Skeleton className="mt-1.5 h-2 w-3/5 max-w-[120px]" />
              ) : null}
            </div>
          ))}
        </div>
      ))}
    </div>
  );
}

export function MetricCardSkeleton() {
  return (
    <div className="rounded-2xl border border-border/80 bg-card/80 p-5 shadow-panel">
      <div className="flex items-start justify-between">
        <div className="space-y-3">
          <Skeleton className="h-2.5 w-24" />
          <Skeleton className="h-8 w-16" />
        </div>
        <Skeleton className="h-9 w-9 rounded-lg" />
      </div>
      <div className="mt-5 flex items-end justify-between">
        <Skeleton className="h-2.5 w-32" />
        <Skeleton className="h-5 w-16" />
      </div>
    </div>
  );
}
