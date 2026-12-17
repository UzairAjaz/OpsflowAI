import {
  ArrowLeft,
  ArrowRight,
  Check,
  Cloud,
  FolderGit2,
  GitBranch,
  KeyRound,
  LifeBuoy,
  Plus,
  ShieldCheck,
  Trash2,
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";

import { CopyButton } from "@/components/copy-button";
import { PageHeader } from "@/components/page-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { Spinner } from "@/components/ui/spinner";
import { Switch } from "@/components/ui/switch";
import {
  useAwsSetupInfo,
  useSaveAwsCredential,
  useValidateAwsCredential,
} from "@/hooks/use-credentials";
import { usePrincipal } from "@/hooks/use-principal";
import { useCreateProject, useProjects } from "@/hooks/use-projects";
import { clearOnboardingSkip } from "@/lib/onboarding";
import { notifySuccess } from "@/lib/toast";
import { cn } from "@/lib/utils";
import type {
  AwsCredentialInput,
  AwsCredentialType,
  AwsValidationResult,
  ProjectCreate,
  RoutingFallback,
} from "@/types/api";

const steps = [
  {
    id: 1,
    label: "Project",
    description: "Repository and default branch",
  },
  {
    id: 2,
    label: "AWS connection",
    description: "IAM role or access keys",
  },
  {
    id: 3,
    label: "Routing",
    description: "Log groups → branches",
  },
  {
    id: 4,
    label: "Review",
    description: "Create and validate",
  },
] as const;

const regions = [
  "us-east-1",
  "us-east-2",
  "us-west-1",
  "us-west-2",
  "eu-west-1",
  "eu-west-2",
  "eu-central-1",
  "eu-north-1",
  "ap-southeast-1",
  "ap-southeast-2",
  "ap-northeast-1",
  "ap-south-1",
];

type RouteDraft = {
  logGroup: string;
  environment: string;
  targetBranch: string;
};

function generateExternalId(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `opsflow-${Date.now()}-${Math.random().toString(36).slice(2)}`;
}

function isGitUrl(value: string): boolean {
  return /^(https:\/\/|git@)/.test(value.trim());
}

export function OnboardingPage() {
  const navigate = useNavigate();
  const principal = usePrincipal();
  const projects = useProjects();
  const awsSetup = useAwsSetupInfo();
  const createProject = useCreateProject();
  const validateAws = useValidateAwsCredential();
  const saveCredential = useSaveAwsCredential();

  const [step, setStep] = useState(1);
  const [service, setService] = useState("");
  const [repoUrl, setRepoUrl] = useState("");
  const [targetBranch, setTargetBranch] = useState("main");
  const [testCommand, setTestCommand] = useState("");
  const [localRepoRoot, setLocalRepoRoot] = useState("");
  const [githubInstallationId, setGithubInstallationId] = useState("");
  const [enabled, setEnabled] = useState(true);
  const [codeFixEnabled, setCodeFixEnabled] = useState(true);
  const [authType, setAuthType] = useState<AwsCredentialType>("role_arn");
  const [region, setRegion] = useState("us-east-1");
  const [roleArn, setRoleArn] = useState("");
  const [externalId, setExternalId] = useState(generateExternalId);
  const [accessKeyId, setAccessKeyId] = useState("");
  const [secretAccessKey, setSecretAccessKey] = useState("");
  const [logGroups, setLogGroups] = useState<string[]>([""]);
  const [routes, setRoutes] = useState<RouteDraft[]>([]);
  const [routingFallback, setRoutingFallback] =
    useState<RoutingFallback>("project_branch");
  const [validation, setValidation] = useState<AwsValidationResult | null>(null);
  const [createdProjectId, setCreatedProjectId] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const activeMembership = principal.data?.memberships?.find(
    (membership) => membership.tenant_id === principal.data?.tenant_id,
  );
  const workspaceName =
    activeMembership?.name ?? principal.data?.tenant_id ?? "Your workspace";

  const cleanedLogGroups = useMemo(
    () =>
      Array.from(
        new Set(
          logGroups.map((value) => value.trim()).filter((value) => value.length > 0),
        ),
      ),
    [logGroups],
  );

  // Changing credential inputs invalidates a previous test result.
  useEffect(() => {
    setValidation(null);
  }, [
    authType,
    region,
    roleArn,
    externalId,
    accessKeyId,
    secretAccessKey,
    logGroups.join("\n"),
  ]);

  useEffect(() => {
    if (!validation) return;
    setRoutes((current) =>
      validation.log_groups.map((group) => {
        const existing = current.find((route) => route.logGroup === group);
        return (
          existing ?? {
            logGroup: group,
            environment: "",
            targetBranch: targetBranch || "main",
          }
        );
      }),
    );
  }, [validation, targetBranch]);

  function credentialPayload(): AwsCredentialInput {
    return {
      auth_type: authType,
      region,
      role_arn: authType === "role_arn" ? roleArn.trim() : null,
      external_id: authType === "role_arn" ? externalId.trim() : null,
      access_key_id: authType === "access_key" ? accessKeyId.trim() : null,
      secret_access_key:
        authType === "access_key" ? secretAccessKey : null,
      log_groups: cleanedLogGroups,
    };
  }

  function validateStepOne(): boolean {
    if (!service.trim()) {
      setError("Project name is required.");
      return false;
    }
    if (!isGitUrl(repoUrl)) {
      setError("Enter a GitHub repository URL.");
      return false;
    }
    if (!targetBranch.trim()) {
      setError("Default target branch is required.");
      return false;
    }
    setError("");
    return true;
  }

  async function testAwsConnection() {
    setError("");
    if (!cleanedLogGroups.length) {
      setError("Add at least one CloudWatch log group.");
      return;
    }
    try {
      const result = await validateAws.mutateAsync(credentialPayload());
      setValidation(result);
      notifySuccess("AWS connection verified.");
    } catch (validationError) {
      setValidation(null);
      const message =
        validationError instanceof Error
          ? validationError.message
          : "AWS validation failed.";
      setError(message);
    }
  }

  function goNext() {
    setError("");
    if (step === 1) {
      if (!validateStepOne()) return;
      setStep(2);
      return;
    }
    if (step === 2) {
      if (!validation) {
        setError("Validate the AWS connection before continuing.");
        return;
      }
      setStep(3);
      return;
    }
    if (step === 3) {
      if (!routes.length) {
        setError("Add at least one environment route.");
        return;
      }
      const incomplete = routes.find(
        (route) => !route.targetBranch.trim(),
      );
      if (incomplete) {
        setError(`Choose a target branch for ${incomplete.logGroup}.`);
        return;
      }
      setStep(4);
    }
  }

  function goBack() {
    setError("");
    setStep((current) => Math.max(1, current - 1));
  }

  async function createWorkspaceProject() {
    setError("");
    setSubmitting(true);
    try {
      let projectId = createdProjectId;
      if (!projectId) {
        const body: ProjectCreate = {
          service: service.trim(),
          repo_url: repoUrl.trim(),
          target_branch: targetBranch.trim(),
          routing_fallback: routingFallback,
          routes: routes.map((route) => ({
            source_log_group: route.logGroup,
            target_branch: route.targetBranch.trim(),
            environment: route.environment.trim() || null,
          })),
          github_installation_id: githubInstallationId.trim()
            ? Number(githubInstallationId)
            : null,
          test_command: testCommand.trim() || null,
          local_repo_root: localRepoRoot.trim() || null,
          enabled,
          code_fix_enabled: codeFixEnabled,
        };
        const project = await createProject.mutateAsync(body);
        projectId = project.mapping_id;
        setCreatedProjectId(projectId);
      }

      await saveCredential.mutateAsync({
        projectId,
        body: credentialPayload(),
      });
      notifySuccess("Project and AWS connection saved.");
      clearOnboardingSkip(principal.data?.tenant_id);
      navigate("/setup-complete", { replace: true });
    } catch (createError) {
      const message =
        createError instanceof Error
          ? createError.message
          : "Could not create the project.";
      setError(
        createdProjectId
          ? `${message} The project was created, but the AWS credentials were not saved. Click create again to retry.`
          : message,
      );
    } finally {
      setSubmitting(false);
    }
  }

  const opsflowAccountId =
    awsSetup.data?.opsflow_account_id ?? "<OPSFLOW_AWS_ACCOUNT>";
  const trustPolicy = `{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Principal": { "AWS": "arn:aws:iam::${opsflowAccountId}:root" },
      "Action": "sts:AssumeRole",
      "Condition": {
        "StringEquals": { "sts:ExternalId": "${externalId}" }
      }
    }
  ]
}`;

  const rolePolicy = `{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": ["logs:DescribeLogGroups", "logs:FilterLogEvents"],
      "Resource": "*"
    }
  ]
}`;

  return (
    <div className="space-y-5">
      <PageHeader
        eyebrow={`Workspace · ${workspaceName}`}
        title="Set up your first project"
        description="Connect a repository, validate read-only AWS access, and map CloudWatch log groups to Git branches."
        actions={
          <Button asChild variant="outline" size="sm">
            <Link to="/help">
              <LifeBuoy className="h-3.5 w-3.5" />
              Setup help
            </Link>
          </Button>
        }
      />

      {projects.data && projects.data.length > 0 ? (
        <div className="rounded-xl border border-info/20 bg-info/10 px-3 py-2.5 text-[11px] leading-5 text-info">
          This workspace already has {projects.data.length} project
          {projects.data.length === 1 ? "" : "s"}. You can still add another one
          here, or manage existing projects in{" "}
          <Link to="/projects" className="font-medium underline underline-offset-2">
            Projects
          </Link>
          .
        </div>
      ) : null}

      <div className="grid gap-4 lg:grid-cols-[245px_minmax(0,1fr)]">
        <Card className="h-fit p-3">
          <div className="space-y-1">
            {steps.map((item) => {
              const active = step === item.id;
              const complete = step > item.id;
              return (
                <div
                  key={item.id}
                  className={cn(
                    "flex items-start gap-2.5 rounded-lg px-2.5 py-2.5",
                    active && "bg-primary/10",
                  )}
                >
                  <span
                    className={cn(
                      "mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full border text-[10px] font-medium",
                      complete && "border-success/30 bg-success/10 text-success",
                      active && "border-primary/40 bg-primary/15 text-primary",
                      !complete &&
                        !active &&
                        "border-border/70 bg-surface/50 text-muted-foreground",
                    )}
                  >
                    {complete ? <Check className="h-3 w-3" /> : item.id}
                  </span>
                  <div className="min-w-0">
                    <p
                      className={cn(
                        "text-[11px] font-medium",
                        active ? "text-foreground" : "text-muted-foreground",
                      )}
                    >
                      {item.label}
                    </p>
                    <p className="mt-0.5 text-[9px] leading-4 text-muted-foreground">
                      {item.description}
                    </p>
                  </div>
                </div>
              );
            })}
          </div>
          <div className="mt-3 border-t border-border/50 px-2.5 pt-3">
            <p className="text-[10px] leading-4 text-muted-foreground">
              Need the AWS or GitHub walkthrough? Open{" "}
              <Link to="/help" className="text-primary hover:underline">
                Help
              </Link>
              .
            </p>
          </div>
        </Card>

        <Card className="overflow-hidden">
          <div className="border-b border-border/60 bg-surface/30 px-5 py-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <p className="mono-label">
                  Step {step} of {steps.length}
                </p>
                <h2 className="mt-1 text-sm font-semibold">
                  {steps[step - 1].label}
                </h2>
              </div>
              <Badge variant="outline">{steps[step - 1].description}</Badge>
            </div>
          </div>

          <div className="p-5">
            {step === 1 ? (
              <div className="space-y-5">
                <div className="grid gap-4 sm:grid-cols-2">
                  <div className="space-y-1.5">
                    <Label htmlFor="onboard-service">Project name</Label>
                    <Input
                      id="onboard-service"
                      value={service}
                      onChange={(event) => setService(event.target.value)}
                      placeholder="e.g., payment-service"
                      autoComplete="off"
                    />
                    <p className="text-[10px] text-muted-foreground">
                      Must match the service name in the alert.
                    </p>
                  </div>
                  <div className="space-y-1.5">
                    <Label htmlFor="onboard-branch">Default target branch</Label>
                    <Input
                      id="onboard-branch"
                      value={targetBranch}
                      onChange={(event) => setTargetBranch(event.target.value)}
                      placeholder="main"
                      autoComplete="off"
                    />
                  </div>
                  <div className="space-y-1.5 sm:col-span-2">
                    <Label htmlFor="onboard-repo">GitHub repository URL</Label>
                    <Input
                      id="onboard-repo"
                      value={repoUrl}
                      onChange={(event) => setRepoUrl(event.target.value)}
                      placeholder="https://github.com/your-org/your-repo"
                      autoComplete="off"
                    />
                  </div>
                  <div className="space-y-1.5">
                    <Label htmlFor="onboard-test">Test command (optional)</Label>
                    <Input
                      id="onboard-test"
                      value={testCommand}
                      onChange={(event) => setTestCommand(event.target.value)}
                      placeholder="e.g., npm test or python -m pytest"
                      autoComplete="off"
                    />
                  </div>
                  <div className="space-y-1.5">
                    <Label htmlFor="onboard-root">
                      Local repository path (optional)
                    </Label>
                    <Input
                      id="onboard-root"
                      value={localRepoRoot}
                      onChange={(event) => setLocalRepoRoot(event.target.value)}
                      placeholder="/path/to/your/local/repo"
                      autoComplete="off"
                    />
                    <p className="text-[10px] text-muted-foreground">
                      Needed only for local patch validation and test execution.
                    </p>
                  </div>
                  <div className="space-y-1.5 sm:col-span-2">
                    <Label htmlFor="onboard-github-install">
                      GitHub App installation ID (optional)
                    </Label>
                    <Input
                      id="onboard-github-install"
                      type="number"
                      min={1}
                      value={githubInstallationId}
                      onChange={(event) =>
                        setGithubInstallationId(event.target.value)
                      }
                      placeholder="e.g., 12345678"
                      autoComplete="off"
                    />
                    <p className="text-[10px] text-muted-foreground">
                      Use a per-project installation when the repository belongs to
                      a different GitHub organization.
                    </p>
                  </div>
                </div>

                <div className="grid gap-3 sm:grid-cols-2">
                  <div className="flex items-center justify-between gap-3 rounded-xl border border-border/60 bg-surface/30 p-3">
                    <div>
                      <p className="text-[11px] font-medium">Project enabled</p>
                      <p className="mt-0.5 text-[10px] text-muted-foreground">
                        Allow OpsFlow to use this project.
                      </p>
                    </div>
                    <Switch checked={enabled} onCheckedChange={setEnabled} />
                  </div>
                  <div className="flex items-center justify-between gap-3 rounded-xl border border-border/60 bg-surface/30 p-3">
                    <div>
                      <p className="text-[11px] font-medium">Code fixes enabled</p>
                      <p className="mt-0.5 text-[10px] text-muted-foreground">
                        Allow patches and Draft PRs.
                      </p>
                    </div>
                    <Switch
                      checked={codeFixEnabled}
                      onCheckedChange={setCodeFixEnabled}
                    />
                  </div>
                </div>
              </div>
            ) : null}

            {step === 2 ? (
              <div className="space-y-5">
                <div className="grid gap-3 sm:grid-cols-2">
                  {(
                    [
                      {
                        value: "role_arn" as const,
                        label: "IAM role assumption",
                        description:
                          "Recommended. No long-lived access keys are stored.",
                        icon: ShieldCheck,
                      },
                      {
                        value: "access_key" as const,
                        label: "Access key / secret",
                        description:
                          "Encrypted at rest. Use only if role assumption is not possible.",
                        icon: KeyRound,
                      },
                    ] as const
                  ).map((option) => {
                    const Icon = option.icon;
                    return (
                      <button
                        key={option.value}
                        type="button"
                        onClick={() => setAuthType(option.value)}
                        className={cn(
                          "rounded-xl border p-4 text-left transition-colors",
                          authType === option.value
                            ? "border-primary/40 bg-primary/10"
                            : "border-border/60 bg-surface/30 hover:bg-accent/30",
                        )}
                      >
                        <div className="flex items-start justify-between gap-2">
                          <Icon className="h-4 w-4 text-muted-foreground" />
                          {authType === option.value ? (
                            <Badge variant="ai">Selected</Badge>
                          ) : null}
                        </div>
                        <p className="mt-3 text-[12px] font-medium">
                          {option.label}
                        </p>
                        <p className="mt-1 text-[10px] leading-4 text-muted-foreground">
                          {option.description}
                        </p>
                      </button>
                    );
                  })}
                </div>

                <div className="grid gap-4 sm:grid-cols-2">
                  <div className="space-y-1.5">
                    <Label htmlFor="onboard-region">AWS region</Label>
                    <Select
                      id="onboard-region"
                      value={region}
                      onChange={(event) => setRegion(event.target.value)}
                    >
                      {regions.map((value) => (
                        <option key={value} value={value}>
                          {value}
                        </option>
                      ))}
                    </Select>
                  </div>
                  {authType === "role_arn" ? (
                    <>
                      <div className="space-y-1.5 sm:col-span-2">
                        <Label htmlFor="onboard-role-arn">IAM role ARN</Label>
                        <Input
                          id="onboard-role-arn"
                          value={roleArn}
                          onChange={(event) => setRoleArn(event.target.value)}
                          placeholder="arn:aws:iam::123456789012:role/OpsFlowReadOnly"
                          autoComplete="off"
                        />
                      </div>
                      <div className="space-y-1.5 sm:col-span-2">
                        <Label htmlFor="onboard-external-id">External ID</Label>
                        <div className="flex items-center gap-2">
                          <Input
                            id="onboard-external-id"
                            value={externalId}
                            onChange={(event) => setExternalId(event.target.value)}
                            autoComplete="off"
                          />
                          <CopyButton value={externalId} label="Copy ExternalId" />
                        </div>
                        <p className="text-[10px] leading-4 text-muted-foreground">
                          Put this value in the role trust policy. It is stored
                          encrypted with the credentials.
                        </p>
                        <p className="text-[10px] leading-4 text-muted-foreground">
                          OpsFlow AWS account:{" "}
                          <span className="font-mono text-foreground/80">
                            {awsSetup.data?.opsflow_account_id ?? "not configured"}
                          </span>
                        </p>
                      </div>
                    </>
                  ) : (
                    <>
                      <div className="space-y-1.5">
                        <Label htmlFor="onboard-access-key">Access key ID</Label>
                        <Input
                          id="onboard-access-key"
                          value={accessKeyId}
                          onChange={(event) => setAccessKeyId(event.target.value)}
                          placeholder="AKIA..."
                          autoComplete="off"
                        />
                      </div>
                      <div className="space-y-1.5">
                        <Label htmlFor="onboard-secret-key">Secret access key</Label>
                        <Input
                          id="onboard-secret-key"
                          type="password"
                          value={secretAccessKey}
                          onChange={(event) =>
                            setSecretAccessKey(event.target.value)
                          }
                          placeholder="••••••••••••••••"
                          autoComplete="new-password"
                        />
                      </div>
                    </>
                  )}
                </div>

                <div className="space-y-2">
                  <div className="flex items-center justify-between">
                    <Label>CloudWatch log groups</Label>
                    <Button
                      type="button"
                      size="xs"
                      variant="outline"
                      onClick={() => setLogGroups((current) => [...current, ""])}
                      disabled={logGroups.length >= 20}
                    >
                      <Plus className="h-3 w-3" />
                      Add log group
                    </Button>
                  </div>
                  {logGroups.map((value, index) => (
                    <div key={index} className="flex items-center gap-2">
                      <Input
                        value={value}
                        onChange={(event) =>
                          setLogGroups((current) =>
                            current.map((item, itemIndex) =>
                              itemIndex === index ? event.target.value : item,
                            ),
                          )
                        }
                        placeholder="/opsflow/api-prod"
                        autoComplete="off"
                        aria-label={`CloudWatch log group ${index + 1}`}
                      />
                      <Button
                        type="button"
                        variant="ghost"
                        size="icon"
                        onClick={() =>
                          setLogGroups((current) =>
                            current.filter((_, itemIndex) => itemIndex !== index),
                          )
                        }
                        disabled={logGroups.length <= 1}
                        aria-label={`Remove log group ${index + 1}`}
                      >
                        <Trash2 className="h-3.5 w-3.5 text-muted-foreground" />
                      </Button>
                    </div>
                  ))}
                  <p className="text-[10px] text-muted-foreground">
                    OpsFlow needs <span className="font-mono">logs:DescribeLogGroups</span>{" "}
                    and <span className="font-mono">logs:FilterLogEvents</span>.
                  </p>
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  <Button
                    type="button"
                    variant="outline"
                    onClick={() => void testAwsConnection()}
                    disabled={validateAws.isPending}
                  >
                    {validateAws.isPending ? <Spinner /> : <Cloud className="h-3.5 w-3.5" />}
                    {validateAws.isPending ? "Testing connection…" : "Test connection"}
                  </Button>
                  {validation ? (
                    <Badge variant="success">
                      <Check className="h-2.5 w-2.5" />
                      {validation.account_id} · {validation.log_groups.length} log group
                      {validation.log_groups.length === 1 ? "" : "s"}
                    </Badge>
                  ) : null}
                </div>

                {authType === "role_arn" ? (
                  <details className="rounded-xl border border-border/60 bg-surface/25 p-3">
                    <summary className="cursor-pointer text-[11px] font-medium">
                      Show the IAM trust and permission policy
                    </summary>
                    <div className="mt-3 space-y-3">
                      <div>
                        <div className="mb-1 flex items-center justify-between">
                          <p className="mono-label">Trust policy</p>
                          <CopyButton value={trustPolicy} label="Copy trust policy" />
                        </div>
                        <pre className="max-h-56 overflow-auto rounded-lg border border-border/50 bg-background p-3 font-mono text-[10px] leading-4 text-foreground/80">
                          {trustPolicy}
                        </pre>
                      </div>
                      <div>
                        <div className="mb-1 flex items-center justify-between">
                          <p className="mono-label">Read-only permission policy</p>
                          <CopyButton value={rolePolicy} label="Copy permission policy" />
                        </div>
                        <pre className="max-h-48 overflow-auto rounded-lg border border-border/50 bg-background p-3 font-mono text-[10px] leading-4 text-foreground/80">
                          {rolePolicy}
                        </pre>
                      </div>
                    </div>
                  </details>
                ) : null}
              </div>
            ) : null}

            {step === 3 ? (
              <div className="space-y-4">
                <div className="rounded-xl border border-border/60 bg-surface/25 p-3">
                  <div className="flex items-start gap-2.5">
                    <GitBranch className="mt-0.5 h-4 w-4 text-info" />
                    <div>
                      <p className="text-[11px] font-medium">
                        Environment routing
                      </p>
                      <p className="mt-0.5 text-[10px] leading-4 text-muted-foreground">
                        Each CloudWatch log group resolves to a target branch. OpsFlow
                        snapshots this decision on the incident.
                      </p>
                    </div>
                  </div>
                </div>

                <div className="space-y-2">
                  {routes.map((route, index) => (
                    <div
                      key={route.logGroup}
                      className="grid gap-3 rounded-xl border border-border/60 bg-surface/25 p-3 md:grid-cols-[minmax(0,1.6fr)_minmax(0,0.8fr)_minmax(0,1fr)]"
                    >
                      <div>
                        <p className="mono-label">Source log group</p>
                        <p className="mt-1 break-all font-mono text-[10px] text-foreground/85">
                          {route.logGroup}
                        </p>
                      </div>
                      <div className="space-y-1">
                        <Label htmlFor={`route-env-${index}`} className="text-[10px]">
                          Environment
                        </Label>
                        <Input
                          id={`route-env-${index}`}
                          value={route.environment}
                          onChange={(event) =>
                            setRoutes((current) =>
                              current.map((item, itemIndex) =>
                                itemIndex === index
                                  ? { ...item, environment: event.target.value }
                                  : item,
                              ),
                            )
                          }
                          placeholder="prod"
                        />
                      </div>
                      <div className="space-y-1">
                        <Label
                          htmlFor={`route-branch-${index}`}
                          className="text-[10px]"
                        >
                          Target branch
                        </Label>
                        <Input
                          id={`route-branch-${index}`}
                          value={route.targetBranch}
                          onChange={(event) =>
                            setRoutes((current) =>
                              current.map((item, itemIndex) =>
                                itemIndex === index
                                  ? { ...item, targetBranch: event.target.value }
                                  : item,
                              ),
                            )
                          }
                          placeholder="main"
                        />
                      </div>
                    </div>
                  ))}
                </div>

                <div className="space-y-1.5">
                  <Label htmlFor="onboard-fallback">
                    If an alert&apos;s log group isn&apos;t listed
                  </Label>
                  <Select
                    id="onboard-fallback"
                    value={routingFallback}
                    onChange={(event) =>
                      setRoutingFallback(event.target.value as RoutingFallback)
                    }
                  >
                    <option value="project_branch">
                      Use the default branch ({targetBranch || "main"})
                    </option>
                    <option value="manual_review">Hold for manual routing</option>
                    <option value="analysis_only">
                      Analyze only — never open a PR
                    </option>
                  </Select>
                  <p className="text-[10px] leading-4 text-muted-foreground">
                    {routingFallback === "project_branch"
                      ? `Unmatched alerts will use ${targetBranch || "main"} as the Draft PR base.`
                      : routingFallback === "manual_review"
                        ? "Unmatched alerts are ingested with status Awaiting routing."
                        : "Unmatched alerts are analyzed but no branch or PR is created."}
                  </p>
                </div>
              </div>
            ) : null}

            {step === 4 ? (
              <div className="space-y-4">
                <div className="grid gap-3 sm:grid-cols-2">
                  <div className="rounded-xl border border-border/60 bg-surface/30 p-4">
                    <p className="mono-label">Project</p>
                    <p className="mt-2 text-sm font-semibold">{service}</p>
                    <p className="mt-1 break-all font-mono text-[10px] text-muted-foreground">
                      {repoUrl}
                    </p>
                    <div className="mt-3 flex flex-wrap gap-1.5">
                      <Badge variant="outline">
                        <GitBranch className="h-2.5 w-2.5" />
                        {targetBranch}
                      </Badge>
                      <Badge variant={enabled ? "success" : "outline"}>
                        Project {enabled ? "enabled" : "disabled"}
                      </Badge>
                      <Badge variant={codeFixEnabled ? "success" : "warning"}>
                        Code fixes {codeFixEnabled ? "enabled" : "paused"}
                      </Badge>
                    </div>
                  </div>
                  <div className="rounded-xl border border-border/60 bg-surface/30 p-4">
                    <p className="mono-label">AWS connection</p>
                    <p className="mt-2 flex items-center gap-2 text-sm font-semibold">
                      <Cloud className="h-4 w-4 text-info" />
                      {validation?.account_id ?? "Not validated"}
                    </p>
                    <p className="mt-1 break-all font-mono text-[10px] text-muted-foreground">
                      {validation?.arn ?? "—"}
                    </p>
                    <p className="mt-2 text-[10px] text-muted-foreground">
                      {authType === "role_arn"
                        ? "IAM role assumption"
                        : `Access key ending ${accessKeyId.slice(-4) || "—"}`}
                    </p>
                  </div>
                </div>

                <div className="rounded-xl border border-border/60 bg-surface/25 p-4">
                  <p className="mono-label">Environment routes</p>
                  <div className="mt-2 space-y-1.5">
                    {routes.map((route) => (
                      <div
                        key={route.logGroup}
                        className="flex flex-wrap items-center gap-2 rounded-lg border border-border/50 bg-card/60 px-2.5 py-2"
                      >
                        <span className="min-w-0 flex-1 truncate font-mono text-[10px] text-muted-foreground">
                          {route.logGroup}
                        </span>
                        {route.environment ? (
                          <Badge variant="outline">{route.environment}</Badge>
                        ) : null}
                        <span className="text-muted-foreground/50">→</span>
                        <span className="font-mono text-[10px]">
                          {route.targetBranch}
                        </span>
                      </div>
                    ))}
                  </div>
                </div>

                <div className="rounded-xl border border-ai/20 bg-ai/[0.05] p-3 text-[10px] leading-5 text-muted-foreground">
                  <p className="font-medium text-foreground">Credentials are write-only</p>
                  <p className="mt-1">
                    OpsFlow encrypts the AWS credential with AES-256-GCM. It is
                    never returned to the browser after saving. This wizard will
                    create the project first, then save and validate the
                    connection.
                  </p>
                </div>
              </div>
            ) : null}

            {error ? (
              <p className="mt-4 rounded-lg border border-critical/20 bg-critical/10 px-3 py-2 text-[11px] leading-5 text-critical">
                {error}
              </p>
            ) : null}
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border/60 bg-surface/30 px-5 py-3">
            <Button
              type="button"
              variant="ghost"
              size="sm"
              onClick={goBack}
              disabled={step === 1 || submitting}
            >
              <ArrowLeft className="h-3.5 w-3.5" />
              Back
            </Button>
            {step < 4 ? (
              <Button type="button" size="sm" onClick={goNext}>
                Continue
                <ArrowRight className="h-3.5 w-3.5" />
              </Button>
            ) : (
              <Button
                type="button"
                size="sm"
                onClick={() => void createWorkspaceProject()}
                disabled={submitting}
              >
                {submitting ? <Spinner /> : <FolderGit2 className="h-3.5 w-3.5" />}
                {submitting
                  ? "Creating project…"
                  : createdProjectId
                    ? "Retry credentials"
                    : "Create project"}
              </Button>
            )}
          </div>
        </Card>
      </div>

      <div className="flex flex-wrap items-center gap-3 text-[10px] text-muted-foreground">
        <span className="inline-flex items-center gap-1.5">
          <ShieldCheck className="h-3 w-3 text-success" />
          Credentials encrypted at rest
        </span>
        <span className="inline-flex items-center gap-1.5">
          <KeyRound className="h-3 w-3 text-muted-foreground" />
          IAM role preferred over access keys
        </span>
      </div>
    </div>
  );
}
