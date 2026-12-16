import {
  ArrowRight,
  BookOpen,
  CheckCircle2,
  Compass,
  GitPullRequest,
  KeyRound,
  LifeBuoy,
  LockKeyhole,
  ShieldCheck,
  TerminalSquare,
} from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";

import { CopyButton } from "@/components/copy-button";
import { ProductTour } from "@/components/onboarding/product-tour";
import { PageHeader } from "@/components/page-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";

const trustPolicy = `{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Principal": { "AWS": "arn:aws:iam::<OPSFLOW_AWS_ACCOUNT>:root" },
      "Action": "sts:AssumeRole",
      "Condition": {
        "StringEquals": { "sts:ExternalId": "<EXTERNAL_ID>" }
      }
    }
  ]
}`;

const permissionPolicy = `{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": ["logs:DescribeLogGroups", "logs:FilterLogEvents"],
      "Resource": "*"
    }
  ]
}`;

function Step({
  number,
  title,
  description,
}: {
  number: number;
  title: string;
  description: string;
}) {
  return (
    <div className="flex items-start gap-3 rounded-xl border border-border/50 bg-surface/25 p-3">
      <span className="mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full border border-border/70 bg-card font-mono text-[9px] text-muted-foreground">
        {number}
      </span>
      <div>
        <p className="text-[11px] font-medium">{title}</p>
        <p className="mt-0.5 text-[10px] leading-4 text-muted-foreground">
          {description}
        </p>
      </div>
    </div>
  );
}

export function HelpPage() {
  const [tourOpen, setTourOpen] = useState(false);

  return (
    <div className="space-y-5">
      <PageHeader
        eyebrow="Operator handbook"
        title="Help & setup"
        description="Everything needed to connect AWS and GitHub, understand the remediation pipeline, and troubleshoot the first project."
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => setTourOpen(true)}
            >
              <Compass className="h-3.5 w-3.5" />
              Quick tour
            </Button>
            <Button asChild size="sm">
              <Link to="/onboarding">
                Open setup wizard
                <ArrowRight className="h-3.5 w-3.5" />
              </Link>
            </Button>
          </div>
        }
      />

      <Tabs defaultValue="getting-started">
        <TabsList className="w-full justify-start overflow-x-auto">
          <TabsTrigger value="getting-started">Getting started</TabsTrigger>
          <TabsTrigger value="aws">AWS setup</TabsTrigger>
          <TabsTrigger value="github">GitHub</TabsTrigger>
          <TabsTrigger value="pipeline">Pipeline</TabsTrigger>
          <TabsTrigger value="security">Security</TabsTrigger>
          <TabsTrigger value="troubleshooting">Troubleshooting</TabsTrigger>
        </TabsList>

        <TabsContent value="getting-started" className="space-y-4">
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                <BookOpen className="h-3.5 w-3.5 text-muted-foreground" />
                From zero to the first Draft PR
              </CardTitle>
              <p className="mt-1 text-[11px] text-muted-foreground">
                The setup wizard creates the project, validates the AWS connection,
                and saves credentials encrypted at rest.
              </p>
            </CardHeader>
            <CardContent className="space-y-2">
              <Step
                number={1}
                title="Create the project"
                description="Add the GitHub repository, default target branch, and optional test command."
              />
              <Step
                number={2}
                title="Connect AWS"
                description="Prefer an IAM role with an ExternalId. Access keys are supported but encrypted and discouraged."
              />
              <Step
                number={3}
                title="Map log groups to branches"
                description="Each CloudWatch log group resolves to the branch where OpsFlow opens a Draft PR."
              />
              <Step
                number={4}
                title="Create and validate"
                description="OpsFlow creates the project, validates the connection, and stores the credentials write-only."
              />
            </CardContent>
          </Card>

          <div className="grid gap-3 md:grid-cols-3">
            <Link
              to="/onboarding"
              className="rounded-xl border border-border/60 bg-surface/25 p-4 transition-colors hover:border-border hover:bg-accent/30"
            >
              <LifeBuoy className="h-4 w-4 text-primary" />
              <p className="mt-3 text-[12px] font-medium">Setup wizard</p>
              <p className="mt-1 text-[10px] leading-4 text-muted-foreground">
                Create the first project and connect AWS.
              </p>
            </Link>
            <Link
              to="/projects"
              className="rounded-xl border border-border/60 bg-surface/25 p-4 transition-colors hover:border-border hover:bg-accent/30"
            >
              <TerminalSquare className="h-4 w-4 text-info" />
              <p className="mt-3 text-[12px] font-medium">Projects</p>
              <p className="mt-1 text-[10px] leading-4 text-muted-foreground">
                Manage repositories, routes, and code-fix switches.
              </p>
            </Link>
            <Link
              to="/incidents"
              className="rounded-xl border border-border/60 bg-surface/25 p-4 transition-colors hover:border-border hover:bg-accent/30"
            >
              <GitPullRequest className="h-4 w-4 text-ai" />
              <p className="mt-3 text-[12px] font-medium">Incidents</p>
              <p className="mt-1 text-[10px] leading-4 text-muted-foreground">
                Watch errors become evidence-backed Draft PRs.
              </p>
            </Link>
          </div>
        </TabsContent>

        <TabsContent value="aws" className="space-y-4">
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                <ShieldCheck className="h-3.5 w-3.5 text-success" />
                Recommended: IAM role + ExternalId
              </CardTitle>
              <p className="mt-1 text-[11px] text-muted-foreground">
                No long-lived customer access keys are stored. OpsFlow assumes a
                scoped role only when it needs to validate or read logs.
              </p>
            </CardHeader>
            <CardContent className="space-y-4">
              <Step
                number={1}
                title="Create a read-only role"
                description="Use the permission policy below. OpsFlow needs DescribeLogGroups and FilterLogEvents."
              />
              <Step
                number={2}
                title="Add the trust policy"
                description="Replace the OpsFlow account and ExternalId placeholders. The wizard generates the ExternalId for you."
              />
              <Step
                number={3}
                title="Paste the role ARN into the wizard"
                description="OpsFlow validates it with STS and checks each requested log group."
              />

              <div>
                <div className="mb-1 flex items-center justify-between">
                  <p className="mono-label">Trust policy</p>
                  <CopyButton value={trustPolicy} label="Copy trust policy" />
                </div>
                <pre className="max-h-64 overflow-auto rounded-xl border border-border/60 bg-background p-4 font-mono text-[10px] leading-4 text-foreground/80">
                  {trustPolicy}
                </pre>
              </div>

              <div>
                <div className="mb-1 flex items-center justify-between">
                  <p className="mono-label">Read-only permission policy</p>
                  <CopyButton value={permissionPolicy} label="Copy permission policy" />
                </div>
                <pre className="max-h-52 overflow-auto rounded-xl border border-border/60 bg-background p-4 font-mono text-[10px] leading-4 text-foreground/80">
                  {permissionPolicy}
                </pre>
              </div>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                <KeyRound className="h-3.5 w-3.5 text-warning" />
                Fallback: access key + secret
              </CardTitle>
            </CardHeader>
            <CardContent>
              <p className="text-[11px] leading-5 text-muted-foreground">
                If role assumption is not possible, the wizard accepts an access key
                and secret. The secret is encrypted with AES-256-GCM, never returned
                after saving, and never written to logs. Rotate the key immediately
                if it is exposed.
              </p>
              <div className="mt-3 flex flex-wrap gap-2">
                <Badge variant="warning">Long-lived credential</Badge>
                <Badge variant="outline">Encrypted at rest</Badge>
                <Badge variant="outline">Write-only API</Badge>
              </div>
            </CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="github" className="space-y-4">
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                <GitPullRequest className="h-3.5 w-3.5 text-ai" />
                GitHub App installation
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-3">
              <p className="text-[11px] leading-5 text-muted-foreground">
                OpsFlow uses a GitHub App rather than a personal access token.
                Install the App on the target repository and grant the minimum
                permissions:
              </p>
              <div className="grid gap-2 sm:grid-cols-2">
                {[
                  ["Contents", "Read and write", "Read source and create commits"],
                  ["Pull requests", "Read and write", "Open and update Draft PRs"],
                  ["Checks", "Read", "Poll test and lint checks"],
                  ["Metadata", "Read", "Required by GitHub"],
                ].map(([name, access, reason]) => (
                  <div
                    key={name}
                    className="rounded-lg border border-border/50 bg-surface/25 p-3"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <p className="text-[11px] font-medium">{name}</p>
                      <Badge variant="outline">{access}</Badge>
                    </div>
                    <p className="mt-1 text-[10px] text-muted-foreground">{reason}</p>
                  </div>
                ))}
              </div>
              <p className="text-[10px] leading-4 text-muted-foreground">
                The OpsFlow GitHub App credentials are configured server-side.
                Install the App on the repository and optionally enter its
                installation ID in the project form or setup wizard when the
                repository belongs to a different organization. Leave the field
                blank to use the deployment-level installation.
              </p>
            </CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="pipeline" className="space-y-4">
          <Card>
            <CardHeader>
              <CardTitle>Remediation pipeline</CardTitle>
            </CardHeader>
            <CardContent>
              <div className="space-y-2">
                {[
                  "A structured JSON error reaches CloudWatch Logs.",
                  "The subscription filter forwards ERROR/CRITICAL to Lambda → SQS.",
                  "The consumer deduplicates and routes the incident to a target branch.",
                  "The local coding model proposes a minimal patch from the deployed commit.",
                  "Validation checks apply, compile, Ruff, secrets, and project tests.",
                  "OpsFlow opens a Draft PR; a human reviews and merges.",
                  "Verification watches the fingerprint and opens a revert PR if it returns.",
                ].map((item, index) => (
                  <div
                    key={item}
                    className="flex items-start gap-2.5 rounded-lg border border-border/50 bg-surface/25 px-3 py-2"
                  >
                    <span className="mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full border border-border/70 font-mono text-[9px] text-muted-foreground">
                      {index + 1}
                    </span>
                    <span className="text-[11px] leading-5 text-muted-foreground">
                      {item}
                    </span>
                  </div>
                ))}
              </div>
              <p className="mt-3 text-[10px] leading-4 text-muted-foreground">
                OpsFlow never merges a pull request. Human review is the final gate.
              </p>
            </CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="security" className="space-y-4">
          <div className="grid gap-3 md:grid-cols-2">
            {[
              {
                icon: LockKeyhole,
                title: "Credentials encrypted at rest",
                description:
                  "Project AWS credentials are sealed with AES-256-GCM using a server-side master key. Secret values are write-only.",
              },
              {
                icon: ShieldCheck,
                title: "Tenant isolation",
                description:
                  "Every project, incident, approval, and setting is scoped to the signed-in workspace. PostgreSQL RLS adds a second boundary.",
              },
              {
                icon: KeyRound,
                title: "Least privilege",
                description:
                  "The recommended AWS role only needs logs:DescribeLogGroups and logs:FilterLogEvents.",
              },
              {
                icon: GitPullRequest,
                title: "Draft PRs only",
                description:
                  "Patch validation, tests, and CI must pass before a human reviews the change on GitHub.",
              },
            ].map((item) => {
              const Icon = item.icon;
              return (
                <Card key={item.title} className="p-4">
                  <Icon className="h-4 w-4 text-primary" />
                  <p className="mt-3 text-[12px] font-medium">{item.title}</p>
                  <p className="mt-1 text-[10px] leading-4 text-muted-foreground">
                    {item.description}
                  </p>
                </Card>
              );
            })}
          </div>
          <Card className="p-4">
            <div className="flex items-start gap-2.5">
              <CheckCircle2 className="mt-0.5 h-4 w-4 text-success" />
              <p className="text-[11px] leading-5 text-muted-foreground">
                Kill switches are tenant-scoped. The environment master switch,
                global switch, and project switch must all be enabled before a
                patch or Draft PR can be created.
              </p>
            </div>
          </Card>
        </TabsContent>

        <TabsContent value="troubleshooting" className="space-y-4">
          <Card>
            <CardHeader>
              <CardTitle>Common setup errors</CardTitle>
            </CardHeader>
            <CardContent className="space-y-2">
              {[
                {
                  title: "Could not assume the IAM role",
                  detail:
                    "Check the role ARN, the trust policy, and the ExternalId. The ExternalId must match exactly.",
                },
                {
                  title: "CloudWatch log group not found",
                  detail:
                    "The role needs logs:DescribeLogGroups and the log group must exist in the selected region.",
                },
                {
                  title: "AWS rejected the credentials",
                  detail:
                    "Access keys must be active and authorized for STS and CloudWatch Logs. Rotate exposed keys.",
                },
                {
                  title: "Project tests failed",
                  detail:
                    "The incident is stored with tests_failed and no PR is opened. Fix the project test command or environment, then retry the fix.",
                },
              ].map((item) => (
                <div
                  key={item.title}
                  className="rounded-lg border border-border/50 bg-surface/25 p-3"
                >
                  <p className="text-[11px] font-medium">{item.title}</p>
                  <p className="mt-1 text-[10px] leading-4 text-muted-foreground">
                    {item.detail}
                  </p>
                </div>
              ))}
            </CardContent>
          </Card>
          <Card className="p-4">
            <p className="text-[11px] font-medium">Need more detail?</p>
            <p className="mt-1 text-[10px] leading-4 text-muted-foreground">
              The operator guides cover environment routing, edge cases, security,
              and troubleshooting.
            </p>
          </Card>
        </TabsContent>
      </Tabs>
      <ProductTour open={tourOpen} onOpenChange={setTourOpen} />
    </div>
  );
}
