import {
  CheckCircle2,
  CircleDashed,
  CircleSlash,
  FileDiff,
  FlaskConical,
  ShieldCheck,
  TerminalSquare,
  XCircle,
} from "lucide-react";

import { CopyButton } from "@/components/copy-button";
import { EmptyState } from "@/components/empty-state";
import { CodeDiff } from "@/components/incidents/code-diff";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { cn } from "@/lib/utils";
import type { IncidentDetail } from "@/types/api";

type CheckState = "passed" | "failed" | "pending" | "skipped";

type CheckItem = {
  label: string;
  detail: string;
  state: CheckState;
  icon: typeof CheckCircle2;
};

function CheckRow({ item }: { item: CheckItem }) {
  const Icon = item.icon;
  return (
    <div className="flex items-start gap-3 border-b border-border/50 py-3 last:border-0">
      <span
        className={cn(
          "mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-md border",
          item.state === "passed" && "border-success/20 bg-success/10 text-success",
          item.state === "failed" && "border-critical/20 bg-critical/10 text-critical",
          item.state === "pending" && "border-warning/20 bg-warning/10 text-warning",
          item.state === "skipped" && "border-border/60 bg-surface/40 text-muted-foreground",
        )}
      >
        <Icon className="h-3.5 w-3.5" />
      </span>
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="text-[12px] font-medium">{item.label}</p>
          <span
            className={cn(
              "text-[10px] font-medium capitalize",
              item.state === "passed" && "text-success",
              item.state === "failed" && "text-critical",
              item.state === "pending" && "text-warning",
              item.state === "skipped" && "text-muted-foreground",
            )}
          >
            {item.state}
          </span>
        </div>
        <p className="mt-0.5 text-[10px] leading-4 text-muted-foreground">
          {item.detail}
        </p>
      </div>
    </div>
  );
}

function validationChecks(incident: IncidentDetail): CheckItem[] {
  const validation = incident.validation_result;
  const staticResult = validation?.static;
  const errors = staticResult?.errors ?? [];
  const tests = validation?.tests;

  const staticOk = staticResult?.ok ?? false;
  const hasError = (needle: string) =>
    errors.some((error) => error.toLowerCase().includes(needle));

  const applyState: CheckState = staticOk
    ? "passed"
    : hasError("git apply")
      ? "failed"
      : "skipped";
  const compileState: CheckState = staticOk
    ? "passed"
    : hasError("compile")
      ? "failed"
      : "skipped";
  const ruffState: CheckState = staticOk
    ? "passed"
    : hasError("ruff")
      ? "failed"
      : "skipped";
  const secretState: CheckState = staticOk
    ? "passed"
    : hasError("secret")
      ? "failed"
      : "skipped";

  const testStatus = tests?.status ?? "not_run";
  const testState: CheckState =
    testStatus === "passed"
      ? "passed"
      : ["failed", "timeout", "error"].includes(testStatus)
        ? "failed"
        : ["not_configured", "not_run"].includes(testStatus)
          ? "skipped"
          : "pending";

  const ciState: CheckState =
    incident.ci_status === "passed"
      ? "passed"
      : incident.ci_status === "failed"
        ? "failed"
        : incident.ci_status
          ? "pending"
          : "skipped";

  return [
    {
      label: "Patch applies cleanly",
      detail:
        applyState === "passed"
          ? "git apply --check succeeded against the incident commit."
          : errors.find((error) => error.toLowerCase().includes("git apply")) ||
            "No static validation result was recorded.",
      state: applyState,
      icon: applyState === "passed" ? CheckCircle2 : applyState === "failed" ? XCircle : CircleSlash,
    },
    {
      label: "Python compiles",
      detail:
        compileState === "passed"
          ? "The patched file compiled with py_compile."
          : errors.find((error) => error.toLowerCase().includes("compile")) ||
            "Compile status not recorded.",
      state: compileState,
      icon: compileState === "passed" ? CheckCircle2 : compileState === "failed" ? XCircle : CircleSlash,
    },
    {
      label: "Ruff passes",
      detail:
        ruffState === "passed"
          ? "The patched file passed the configured Ruff check."
          : errors.find((error) => error.toLowerCase().includes("ruff")) ||
            "Ruff status not recorded.",
      state: ruffState,
      icon: ruffState === "passed" ? CheckCircle2 : ruffState === "failed" ? XCircle : CircleSlash,
    },
    {
      label: "Secret scan",
      detail:
        secretState === "passed"
          ? "No AWS keys, private keys, or token assignments detected."
          : errors.find((error) => error.toLowerCase().includes("secret")) ||
            "Secret scan status not recorded.",
      state: secretState,
      icon: secretState === "passed" ? ShieldCheck : secretState === "failed" ? XCircle : CircleSlash,
    },
    {
      label: "Project tests",
      detail:
        tests?.command
          ? `${tests.command} · exit ${tests.exit_code ?? "—"} · ${tests.duration_ms} ms`
          : "No test command was configured for this project.",
      state: testState,
      icon:
        testState === "passed"
          ? CheckCircle2
          : testState === "failed"
            ? XCircle
            : testState === "pending"
              ? CircleDashed
              : CircleSlash,
    },
    {
      label: "GitHub Actions CI",
      detail:
        incident.ci_status
          ? `Required checks reported ${incident.ci_status}.`
          : "CI has not reported yet.",
      state: ciState,
      icon:
        ciState === "passed"
          ? CheckCircle2
          : ciState === "failed"
            ? XCircle
            : ciState === "pending"
              ? CircleDashed
              : CircleSlash,
    },
  ];
}

function TestOutput({ incident }: { incident: IncidentDetail }) {
  const tests = incident.validation_result?.tests;
  if (!tests?.output) return null;

  return (
    <div className="overflow-hidden rounded-xl border border-border/60 bg-background">
      <div className="flex items-center gap-2 border-b border-border/50 px-3 py-2">
        <TerminalSquare className="h-3 w-3 text-muted-foreground" />
        <span className="font-mono text-[9px] text-muted-foreground">
          test output
        </span>
        <Badge
          variant={tests.status === "passed" ? "success" : "danger"}
          className="ml-auto"
        >
          exit {tests.exit_code ?? "—"}
        </Badge>
      </div>
      <pre className="scrollbar-thin max-h-64 overflow-auto whitespace-pre-wrap break-words p-4 font-mono text-[10px] leading-4 text-foreground/80">
        {tests.output}
      </pre>
    </div>
  );
}

export function IncidentPatch({ incident }: { incident: IncidentDetail }) {
  if (!incident.patch_diff) {
    return (
      <div className="space-y-4">
        <Card className="p-5">
          <EmptyState
            icon={FileDiff}
            title="No patch generated"
            description={
              incident.fix_error ||
              "The incident did not reach patch generation. Check the timeline for the last pipeline event."
            }
          />
        </Card>
        {incident.fix_error ? (
          <Card className="border-critical/20 bg-critical/[0.04] p-4">
            <p className="text-xs font-medium text-critical">Fix error</p>
            <p className="mt-1 text-[11px] leading-5 text-muted-foreground">
              {incident.fix_error}
            </p>
          </Card>
        ) : null}
      </div>
    );
  }

  const checks = validationChecks(incident);
  const passed = checks.filter((check) => check.state === "passed").length;

  return (
    <div className="space-y-4">
      <Card className="overflow-hidden">
        <CardHeader className="flex-row items-start justify-between space-y-0">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <CardTitle>AI-proposed patch</CardTitle>
              <Badge variant="ai">AI draft</Badge>
            </div>
            <p className="mt-1 text-[11px] text-muted-foreground">
              {incident.model_name
                ? `Generated by ${incident.model_name}`
                : "Generated by the local coding model"}
              {" · human review required"}
            </p>
          </div>
          <CopyButton value={incident.patch_diff} label="Copy patch" />
        </CardHeader>
        <CardContent>
          <CodeDiff diff={incident.patch_diff} />
        </CardContent>
      </Card>

      <Card>
        <CardHeader className="flex-row items-center justify-between space-y-0">
          <div>
            <CardTitle className="flex items-center gap-2">
              <FlaskConical className="h-3.5 w-3.5 text-muted-foreground" />
              Verification evidence
            </CardTitle>
            <p className="mt-1 text-[11px] text-muted-foreground">
              A patch is never sent to GitHub until these checks pass.
            </p>
          </div>
          <Badge variant={passed === checks.length ? "success" : "warning"}>
            {passed}/{checks.length} passed
          </Badge>
        </CardHeader>
        <CardContent>
          <div className="rounded-xl border border-border/60 bg-surface/25 px-3">
            {checks.map((check) => (
              <CheckRow key={check.label} item={check} />
            ))}
          </div>
          <div className="mt-3">
            <TestOutput incident={incident} />
          </div>
        </CardContent>
      </Card>

      {incident.fix_error ? (
        <Card className="border-critical/20 bg-critical/[0.04] p-4">
          <p className="text-xs font-medium text-critical">Fix error</p>
          <p className="mt-1 text-[11px] leading-5 text-muted-foreground">
            {incident.fix_error}
          </p>
        </Card>
      ) : null}
    </div>
  );
}
