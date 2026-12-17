import { Check } from "lucide-react";

import { cn } from "@/lib/utils";

const stages = [
  { key: "ingested", label: "Ingested" },
  { key: "analyzed", label: "Analyzed" },
  { key: "patch", label: "Patch" },
  { key: "pr", label: "PR" },
  { key: "merged", label: "Merged" },
  { key: "verified", label: "Verified" },
];

type IncidentPipelineProps = {
  stage: string;
  status: string;
  analysisOnly: boolean;
};

export function IncidentPipeline({
  stage,
  status,
  analysisOnly,
}: IncidentPipelineProps) {
  const rejected = status === "rejected";
  const foundIndex = stages.findIndex((item) => item.key === stage);
  const currentIndex = rejected ? 0 : Math.max(0, foundIndex);

  return (
    <div className="overflow-hidden rounded-2xl border border-border/80 bg-card/60 shadow-panel">
      <div className="flex items-center justify-between border-b border-border/60 bg-surface/35 px-4 py-2.5">
        <p className="mono-label">Remediation pipeline</p>
        <p className="text-[10px] text-muted-foreground">
          {rejected
            ? "Stopped at review"
            : `Stage ${currentIndex + 1} of ${stages.length} · ${
                stages[currentIndex]?.label ?? ""
              }`}
        </p>
      </div>

      <div className="scrollbar-thin overflow-x-auto px-4 py-4">
        <div className="flex min-w-[680px] items-start">
          {stages.map((item, index) => {
            const failed = rejected && index === 0;
            const completed =
              !rejected &&
              (index < currentIndex ||
                (index === currentIndex && stage === "verified"));
            const active =
              !rejected && !completed && index === currentIndex;

            return (
              <div
                key={item.key}
                className="relative flex flex-1 flex-col items-center"
              >
                {index < stages.length - 1 ? (
                  <span
                    className={cn(
                      "absolute left-[calc(50%+14px)] right-[calc(-50%+14px)] top-[10px] h-px",
                      index < currentIndex
                        ? "bg-gradient-to-r from-success/60 to-success/20"
                        : "bg-border",
                    )}
                    aria-hidden
                  />
                ) : null}

                <div
                  className={cn(
                    "relative z-10 flex h-[21px] w-[21px] items-center justify-center rounded-full border text-[9px] font-medium transition-colors",
                    completed &&
                      "border-success/40 bg-success/15 text-success",
                    active &&
                      "border-primary/60 bg-primary/10 text-primary ring-4 ring-primary/10",
                    !completed &&
                      !active &&
                      !failed &&
                      "border-border bg-card text-muted-foreground/60",
                    failed &&
                      "border-critical/50 bg-critical/10 text-critical ring-4 ring-critical/10",
                  )}
                >
                  {completed ? (
                    <Check className="h-2.5 w-2.5" />
                  ) : active ? (
                    <span className="h-1.5 w-1.5 rounded-full bg-primary" />
                  ) : failed ? (
                    <span className="h-1.5 w-1.5 rounded-full bg-critical" />
                  ) : (
                    index + 1
                  )}
                </div>

                <span
                  className={cn(
                    "mt-2 text-[10px]",
                    completed && "font-medium text-success/90",
                    active && "font-medium text-foreground",
                    failed && "font-medium text-critical",
                    !completed && !active && !failed && "text-muted-foreground/70",
                  )}
                >
                  {item.label}
                </span>
                {active ? (
                  <span className="mt-0.5 text-[9px] text-muted-foreground">
                    Current
                  </span>
                ) : null}
              </div>
            );
          })}
        </div>
      </div>

      <p className="px-4 pb-3 text-[10px] text-muted-foreground sm:hidden">
        Swipe horizontally to see every stage.
      </p>

      {rejected ? (
        <p className="border-t border-critical/15 bg-critical/[0.06] px-4 py-2 text-[10px] text-critical">
          This incident was rejected before a fix was applied.
        </p>
      ) : null}
      {analysisOnly ? (
        <p className="border-t border-border/50 bg-warning/[0.05] px-4 py-2 text-[10px] text-warning">
          Analysis-only incident: code retrieval and patch generation were not
          attempted.
        </p>
      ) : null}
    </div>
  );
}
