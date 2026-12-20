import {
  ArrowRight,
  CheckCircle2,
  Compass,
  GitPullRequest,
  Settings2,
  ShieldCheck,
  Sparkles,
  TriangleAlert,
} from "lucide-react";
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";

import { PageHeader } from "@/components/page-header";
import { ProductTour } from "@/components/onboarding/product-tour";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Spinner } from "@/components/ui/spinner";
import { useSampleIncident } from "@/hooks/use-onboarding";
import { usePrincipal } from "@/hooks/use-principal";
import { notifyError, notifySuccess } from "@/lib/toast";

const nextSteps = [
  {
    icon: TriangleAlert,
    title: "Open the incident queue",
    description: "Search, filter, and inspect incidents as they arrive.",
    href: "/incidents",
  },
  {
    icon: GitPullRequest,
    title: "Review approvals",
    description: "See AI-generated patches and Draft PRs waiting for a human.",
    href: "/approvals",
  },
  {
    icon: Settings2,
    title: "Configure the workspace",
    description: "Manage projects, team access, appearance, audit, and kill switches.",
    href: "/settings",
  },
];

export function SetupCompletePage() {
  const navigate = useNavigate();
  const principal = usePrincipal();
  const [tourOpen, setTourOpen] = useState(false);
  const sample = useSampleIncident();
  const workspaceName =
    principal.data?.memberships?.find(
      (item) => item.tenant_id === principal.data?.tenant_id,
    )?.name ??
    principal.data?.tenant_id ??
    "your workspace";

  async function runSampleIncident() {
    try {
      const result = await sample.mutateAsync();
      notifySuccess("Sample incident created as analysis-only.");
      navigate(`/incidents/${result.thread_id}`);
    } catch (error) {
      notifyError(
        error instanceof Error
          ? error.message
          : "Could not create the sample incident.",
      );
    }
  }

  return (
    <div className="space-y-5">
      <PageHeader
        eyebrow={`Workspace · ${workspaceName}`}
        title="Setup complete"
        description="Your project and AWS connection are saved. Here is how to explore the operations workspace."
        actions={
          <Button asChild variant="outline" size="sm">
            <Link to="/dashboard">
              Open dashboard
              <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          </Button>
        }
      />

      <Card className="overflow-hidden">
        <CardContent className="p-6">
          <div className="flex flex-col gap-4 sm:flex-row sm:items-start">
            <span className="flex h-12 w-12 shrink-0 items-center justify-center rounded-2xl border border-success/25 bg-success/10 text-success">
              <CheckCircle2 className="h-6 w-6" />
            </span>
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="text-xl font-semibold tracking-[-0.025em]">
                  Your project is connected
                </h2>
                <Badge variant="success">Ready</Badge>
              </div>
              <p className="mt-2 max-w-2xl text-[12px] leading-5 text-muted-foreground">
                Incoming errors will now create incidents, resolve the target branch,
                and prepare evidence for human review. The next best step is to see
                one incident flow through the workspace.
              </p>
            </div>
          </div>

          <div className="mt-6 flex flex-wrap items-center gap-2.5">
            <Button
              type="button"
              onClick={() => void runSampleIncident()}
              disabled={sample.isPending}
            >
              {sample.isPending ? <Spinner /> : <Sparkles className="h-3.5 w-3.5" />}
              {sample.isPending ? "Creating sample…" : "Run sample incident"}
            </Button>
            <Button
              type="button"
              variant="outline"
              onClick={() => setTourOpen(true)}
            >
              <Compass className="h-3.5 w-3.5" />
              Take a quick tour
            </Button>
            <Button asChild variant="ghost">
              <Link to="/help">Setup help</Link>
            </Button>
          </div>

          <div className="mt-5 flex items-start gap-2 rounded-xl border border-border/60 bg-surface/30 px-3 py-2.5 text-[10px] leading-5 text-muted-foreground">
            <ShieldCheck className="mt-0.5 h-3.5 w-3.5 shrink-0 text-success" />
            <span>
              The sample incident is <span className="font-medium text-foreground">analysis-only</span>{" "}
              and never calls AWS, the local model, or GitHub. Real errors follow the
              configured pipeline and always stop at a Draft PR for human review.
            </span>
          </div>
        </CardContent>
      </Card>

      <div className="grid gap-3 md:grid-cols-3">
        {nextSteps.map((step) => {
          const Icon = step.icon;
          return (
            <Link
              key={step.title}
              to={step.href}
              className="group rounded-2xl border border-border/70 bg-card p-4 transition-colors hover:border-primary/30 hover:bg-accent/30"
            >
              <div className="flex items-center justify-between">
                <span className="flex h-9 w-9 items-center justify-center rounded-xl border border-border/60 bg-surface/50 text-primary">
                  <Icon className="h-4 w-4" />
                </span>
                <ArrowRight className="h-3.5 w-3.5 text-muted-foreground transition-transform group-hover:translate-x-0.5" />
              </div>
              <p className="mt-4 text-[13px] font-semibold">{step.title}</p>
              <p className="mt-1 text-[11px] leading-5 text-muted-foreground">
                {step.description}
              </p>
            </Link>
          );
        })}
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <GitPullRequest className="h-3.5 w-3.5 text-muted-foreground" />
            What happens when a real error arrives
          </CardTitle>
        </CardHeader>
        <CardContent>
          <div className="grid gap-2 text-[11px] leading-5 text-muted-foreground md:grid-cols-2">
            <p>
              <span className="font-medium text-foreground">1. Ingest.</span>{" "}
              CloudWatch error → normalized alert → deduplicated incident with a
              clear timeline.
            </p>
            <p>
              <span className="font-medium text-foreground">2. Remediate.</span>{" "}
              Local AI proposes a patch and validation/tests run before any PR.
            </p>
            <p>
              <span className="font-medium text-foreground">3. Review.</span>{" "}
              A Draft PR is opened on the routed branch. Only a human merges it.
            </p>
            <p>
              <span className="font-medium text-foreground">4. Verify.</span>{" "}
              OpsFlow watches the error fingerprint after merge and can prepare a
              revert if it returns.
            </p>
          </div>
        </CardContent>
      </Card>

      <ProductTour open={tourOpen} onOpenChange={setTourOpen} />
    </div>
  );
}
