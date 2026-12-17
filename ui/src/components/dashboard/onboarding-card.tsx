import {
  ArrowRight,
  BellRing,
  GitBranch,
  FolderGit2,
} from "lucide-react";
import { Link } from "react-router-dom";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { usePrincipal } from "@/hooks/use-principal";
import { clearOnboardingSkip } from "@/lib/onboarding";

const steps = [
  {
    icon: FolderGit2,
    title: "Connect a repository",
    description:
      "Create a project profile with the repo, default branch, local clone path, and test command.",
    href: "/onboarding",
    action: "Open setup",
  },
  {
    icon: GitBranch,
    title: "Map an environment route",
    description:
      "Point the CloudWatch log group at the branch OpsFlow should target for Draft PRs.",
    href: "/onboarding",
    action: "Open setup",
  },
  {
    icon: BellRing,
    title: "Send a test error",
    description:
      "Run a safe sample incident or trigger a controlled error to see the pipeline.",
    href: "/onboarding",
    action: "Open setup",
  },
];

export function OnboardingCard() {
  const principal = usePrincipal();
  const clearSkip = () => clearOnboardingSkip(principal.data?.tenant_id);

  return (
    <Card>
      <CardHeader className="flex-row items-start justify-between space-y-0">
        <div>
          <CardTitle>Get the pipeline running</CardTitle>
          <p className="mt-1 text-[11px] text-muted-foreground">
            Three steps from an empty workspace to a reviewable Draft PR.
          </p>
        </div>
        <Button asChild size="sm">
          <Link to="/onboarding" onClick={clearSkip}>
            Start setup
            <ArrowRight className="h-3.5 w-3.5" />
          </Link>
        </Button>
      </CardHeader>
      <CardContent>
        <div className="grid gap-3 md:grid-cols-3">
          {steps.map((step, index) => {
            const Icon = step.icon;
            return (
              <Link
                key={step.title}
                to={step.href}
                onClick={clearSkip}
                className="group relative rounded-xl border border-border/60 bg-surface/30 p-4 transition-colors hover:border-border hover:bg-accent/30"
              >
                <div className="flex items-center justify-between">
                  <div className="flex h-9 w-9 items-center justify-center rounded-lg border border-border/60 bg-card text-muted-foreground">
                    <Icon className="h-4 w-4" />
                  </div>
                  <span className="font-mono text-[10px] text-muted-foreground/60">
                    0{index + 1}
                  </span>
                </div>
                <p className="mt-4 text-[13px] font-medium">{step.title}</p>
                <p className="mt-1 text-[11px] leading-5 text-muted-foreground">
                  {step.description}
                </p>
                <span className="mt-3 inline-flex items-center gap-1 text-[11px] font-medium text-primary">
                  {step.action}
                  <ArrowRight className="h-3 w-3 transition-transform group-hover:translate-x-0.5" />
                </span>
              </Link>
            );
          })}
        </div>
      </CardContent>
    </Card>
  );
}
