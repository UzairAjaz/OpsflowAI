import { Check } from "lucide-react";
import { Fragment } from "react";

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
    <div className="rounded-lg border bg-card px-4 py-4">
      <div className="flex min-w-[640px] items-start overflow-x-auto pb-1">
        {stages.map((item, index) => {
          const completed = rejected
            ? index === 0
            : index < currentIndex || (index === currentIndex && stage === "verified");
          const active = !rejected && index === currentIndex && stage !== "verified";
          return (
            <Fragment key={item.key}>
              <div className="flex min-w-[92px] flex-col items-center gap-2">
                <div
                  className={cn(
                    "flex h-6 w-6 items-center justify-center rounded-full border text-[10px] font-medium",
                    completed && "border-foreground bg-foreground text-background",
                    active && "border-foreground bg-foreground text-background",
                    !completed && !active && "border-border bg-card text-muted-foreground",
                  )}
                >
                  {completed ? (
                    <Check className="h-3 w-3" />
                  ) : active ? (
                    <span className="h-1.5 w-1.5 rounded-full bg-background" />
                  ) : (
                    index + 1
                  )}
                </div>
                <span
                  className={cn(
                    "text-[11px]",
                    completed || active
                      ? "font-medium text-foreground"
                      : "text-muted-foreground",
                  )}
                >
                  {item.label}
                </span>
              </div>
              {index < stages.length - 1 ? (
                <div
                  className={cn(
                    "mt-3 h-px flex-1",
                    index < currentIndex ? "bg-foreground/25" : "bg-border",
                  )}
                />
              ) : null}
            </Fragment>
          );
        })}
      </div>
      {rejected ? (
        <p className="mt-3 text-[11px] text-red-600">
          This incident was rejected before a fix was applied.
        </p>
      ) : null}
      {analysisOnly ? (
        <p className="mt-3 text-[11px] text-muted-foreground">
          Analysis-only incident: code retrieval and patch generation were not
          attempted.
        </p>
      ) : null}
    </div>
  );
}
