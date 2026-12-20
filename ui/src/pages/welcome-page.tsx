import {
  ArrowRight,
  CheckCircle2,
  Cloud,
  GitBranch,
  GitPullRequest,
  ShieldCheck,
  Sparkles,
} from "lucide-react";
import { Link, useNavigate } from "react-router-dom";

import { OpsFlowLogo } from "@/components/brand/opsflow-logo";
import { ThemeToggle } from "@/components/theme-toggle";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { usePrincipal } from "@/hooks/use-principal";
import { clearOnboardingSkip, markOnboardingSkipped } from "@/lib/onboarding";

const firstSteps = [
  {
    icon: GitBranch,
    title: "Connect a repository",
    description: "Create a project profile with its branch, test command, and local checkout path.",
  },
  {
    icon: Cloud,
    title: "Connect AWS",
    description: "Prefer an IAM role with ExternalId. OpsFlow only requests read access to CloudWatch Logs.",
  },
  {
    icon: Sparkles,
    title: "Send a test error",
    description: "Run a safe sample incident or send a real CloudWatch error to see the pipeline.",
  },
  {
    icon: GitPullRequest,
    title: "Review a Draft PR",
    description: "A local AI proposes a tested patch. Only a human can merge or deploy it.",
  },
];

export function WelcomePage() {
  const navigate = useNavigate();
  const principal = usePrincipal();
  const tenantId = principal.data?.tenant_id;
  const membership = principal.data?.memberships?.find(
    (item) => item.tenant_id === tenantId,
  );
  const workspaceName =
    membership?.name ?? tenantId ?? "your workspace";
  const name = principal.data?.display_name?.split(" ")[0] || "there";

  function startSetup() {
    clearOnboardingSkip(tenantId);
    navigate("/onboarding");
  }

  function skipForNow() {
    markOnboardingSkipped(tenantId);
    navigate("/dashboard", { replace: true });
  }

  return (
    <div className="auth-layout relative min-h-screen overflow-hidden bg-background">
      <div className="bg-grid auth-grid pointer-events-none absolute inset-0 opacity-40" />
      <div className="auth-orb pointer-events-none absolute -left-24 top-10 h-80 w-80 rounded-full bg-primary/15 blur-[120px]" />
      <div className="auth-orb auth-orb-highlight pointer-events-none absolute -right-24 bottom-0 h-80 w-80 rounded-full bg-highlight/10 blur-[120px]" />

      <header className="relative flex items-center justify-between px-6 py-5 lg:px-10">
        <Link to="/welcome" className="flex items-center">
          <OpsFlowLogo markClassName="h-9" wordmarkClassName="text-[22px]" />
        </Link>
        <ThemeToggle />
      </header>

      <main className="relative mx-auto flex w-full max-w-6xl flex-col justify-center px-6 pb-12 pt-4 lg:min-h-[calc(100vh-92px)] lg:px-10">
        <div className="grid items-center gap-8 lg:grid-cols-[1.05fr_0.95fr]">
          <div className="auth-reveal">
            <Badge variant="outline">
              <CheckCircle2 className="h-3 w-3 text-success" />
              Workspace ready
            </Badge>
            <p className="eyebrow mt-5 text-primary">Welcome to OpsFlow AI</p>
            <h1 className="mt-3 max-w-xl text-[42px] font-semibold leading-[1.04] tracking-[-0.045em]">
              Hello, {name}. Let&apos;s connect your first project.
            </h1>
            <p className="mt-4 max-w-lg text-[13px] leading-6 text-muted-foreground">
              <span className="font-medium text-foreground">{workspaceName}</span> is
              ready. In a few minutes you can turn a real production error into a
              tested, human-reviewed Draft PR.
            </p>

            <div className="mt-7 flex flex-wrap items-center gap-2.5">
              <Button size="lg" onClick={startSetup}>
                Start setup
                <ArrowRight className="h-4 w-4" />
              </Button>
              <Button size="lg" variant="outline" onClick={skipForNow}>
                Skip for now
              </Button>
            </div>
            <p className="mt-3 text-[10px] leading-5 text-muted-foreground">
              Takes about 5 minutes. You can resume from the dashboard or{" "}
              <Link to="/help" className="font-medium text-primary hover:underline">
                open the setup guide
              </Link>
              .
            </p>

            <div className="mt-8 flex flex-wrap items-center gap-x-5 gap-y-2 text-[10px] text-muted-foreground">
              <span className="inline-flex items-center gap-1.5">
                <ShieldCheck className="h-3.5 w-3.5 text-success" />
                Local AI · code stays on your machine
              </span>
              <span className="inline-flex items-center gap-1.5">
                <ShieldCheck className="h-3.5 w-3.5 text-success" />
                Draft PRs only · no auto-merge
              </span>
            </div>
          </div>

          <Card
            className="auth-reveal border-[color:var(--panel-border)] bg-card/90"
            style={{ animationDelay: "140ms" }}
          >
            <CardContent className="p-5 sm:p-6">
              <div className="flex items-center justify-between gap-3">
                <div>
                  <p className="mono-label">Your first 10 minutes</p>
                  <h2 className="mt-1.5 text-base font-semibold tracking-tight">
                    From error to reviewed fix
                  </h2>
                </div>
                <Badge variant="outline">4 steps</Badge>
              </div>

              <div className="mt-5 space-y-2.5">
                {firstSteps.map((step, index) => {
                  const Icon = step.icon;
                  return (
                    <div
                      key={step.title}
                      className="flex items-start gap-3 rounded-xl border border-border/60 bg-surface/30 px-3.5 py-3"
                    >
                      <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-primary/20 bg-primary/10 text-primary">
                        <Icon className="h-3.5 w-3.5" />
                      </span>
                      <div className="min-w-0">
                        <p className="text-[11px] font-medium">
                          <span className="mr-1.5 font-mono text-[9px] text-primary">
                            0{index + 1}
                          </span>
                          {step.title}
                        </p>
                        <p className="mt-1 text-[10px] leading-4 text-muted-foreground">
                          {step.description}
                        </p>
                      </div>
                    </div>
                  );
                })}
              </div>

              <div className="mt-5 flex items-start gap-2 rounded-xl border border-primary/15 bg-primary/[0.04] px-3 py-2.5 text-[10px] leading-5 text-muted-foreground">
                <Sparkles className="mt-0.5 h-3.5 w-3.5 shrink-0 text-primary" />
                After setup, OpsFlow gives you a safe sample incident to explore
                the full workspace without touching AWS or GitHub.
              </div>
            </CardContent>
          </Card>
        </div>
      </main>
    </div>
  );
}
