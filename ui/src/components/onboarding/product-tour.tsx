import {
  ArrowLeft,
  ArrowRight,
  Check,
  GitPullRequest,
  LayoutDashboard,
  Palette,
  ShieldCheck,
  TriangleAlert,
} from "lucide-react";
import { useEffect, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { markProductTourSeen } from "@/lib/onboarding";
import { cn } from "@/lib/utils";

const tourSteps = [
  {
    icon: LayoutDashboard,
    eyebrow: "Overview",
    title: "Mission control at a glance",
    description:
      "The dashboard turns live error activity into a quick operating picture.",
    points: [
      "KPI cards show open, resolved, resurfaced, and awaiting-review work.",
      "Incident volume tracks the last seven days.",
      "Action queue surfaces approvals, Draft PRs, and delivery issues.",
      "System health keeps integrations visible without blocking the core app.",
    ],
  },
  {
    icon: TriangleAlert,
    eyebrow: "Incidents",
    title: "Triage real production errors",
    description:
      "Every distinct error becomes one deduplicated incident with routing and evidence attached.",
    points: [
      "Search by error, file, thread, or PR.",
      "Filter by status, severity, and project.",
      "Open any row to preview the incident before entering the workspace.",
    ],
  },
  {
    icon: GitPullRequest,
    eyebrow: "Incident workspace",
    title: "Evidence before code",
    description:
      "The workspace keeps the human decision and the AI proposal in the same frame.",
    points: [
      "Overview explains the error and its context.",
      "Patch shows the local AI proposal and validation result.",
      "Timeline and Verification track the full evidence chain.",
    ],
  },
  {
    icon: ShieldCheck,
    eyebrow: "Approvals",
    title: "A human makes the final call",
    description:
      "OpsFlow opens Draft PRs only. Nothing is merged or deployed automatically.",
    points: [
      "Review Draft PRs and remediation approvals in one queue.",
      "Use kill switches to pause code fixes per project or workspace.",
      "Every action is recorded in the workspace audit trail.",
    ],
  },
  {
    icon: Palette,
    eyebrow: "Settings",
    title: "Make the workspace yours",
    description:
      "Appearance, team access, integrations, and data controls live in Settings.",
    points: [
      "New sessions start with Cobalt Command in dark mode; switch themes or follow your OS in Settings.",
      "Invite teammates and manage roles from the Team tab.",
      "Review audit history and workspace data controls.",
    ],
  },
];

export function ProductTour({
  open,
  onOpenChange,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const [step, setStep] = useState(0);
  const current = tourSteps[step];
  const isLast = step === tourSteps.length - 1;

  useEffect(() => {
    if (open) setStep(0);
  }, [open]);

  function finish() {
    markProductTourSeen();
    onOpenChange(false);
  }

  function handleOpenChange(next: boolean) {
    if (!next) markProductTourSeen();
    onOpenChange(next);
  }

  const Icon = current.icon;

  return (
    <Dialog open={open} onOpenChange={handleOpenChange}>
      <DialogContent className="max-w-lg">
        <DialogHeader>
          <div className="flex items-center justify-between gap-3">
            <Badge variant="outline">
              Quick tour · {step + 1} of {tourSteps.length}
            </Badge>
            <span className="text-[10px] uppercase tracking-[0.16em] text-muted-foreground">
              {current.eyebrow}
            </span>
          </div>
          <div className="mt-2 flex items-start gap-3">
            <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border border-primary/25 bg-primary/10 text-primary">
              <Icon className="h-4 w-4" />
            </span>
            <div>
              <DialogTitle>{current.title}</DialogTitle>
              <DialogDescription className="mt-1.5">
                {current.description}
              </DialogDescription>
            </div>
          </div>
        </DialogHeader>

        <ul className="space-y-2">
          {current.points.map((point) => (
            <li
              key={point}
              className="flex items-start gap-2.5 rounded-lg border border-border/60 bg-surface/30 px-3 py-2.5 text-[11px] leading-5 text-muted-foreground"
            >
              <span className="mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center rounded-full border border-success/30 bg-success/10 text-success">
                <Check className="h-2.5 w-2.5" />
              </span>
              {point}
            </li>
          ))}
        </ul>

        <div className="flex items-center justify-center gap-1.5">
          {tourSteps.map((item, index) => (
            <button
              key={item.title}
              type="button"
              onClick={() => setStep(index)}
              aria-label={`Go to tour step ${index + 1}`}
              className={cn(
                "h-1.5 rounded-full transition-all",
                index === step ? "w-5 bg-primary" : "w-1.5 bg-border",
              )}
            />
          ))}
        </div>

        <DialogFooter className="items-center justify-between gap-2 sm:justify-between">
          <Button type="button" variant="ghost" size="sm" onClick={finish}>
            Skip tour
          </Button>
          <div className="flex items-center gap-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => setStep((value) => Math.max(0, value - 1))}
              disabled={step === 0}
            >
              <ArrowLeft className="h-3 w-3" />
              Back
            </Button>
            <Button
              type="button"
              size="sm"
              onClick={() => (isLast ? finish() : setStep((value) => value + 1))}
            >
              {isLast ? "Finish" : "Next"}
              {isLast ? <Check className="h-3 w-3" /> : <ArrowRight className="h-3 w-3" />}
            </Button>
          </div>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
