# 05 — Usage Guide

This is the day-to-day workflow for responders and reviewers.

## Dashboard

The dashboard at `/dashboard` gives an operational snapshot:

- **Open incidents** — unresolved incidents, with a 7-day sparkline.
- **Resolved · 7 days** — fixes verified in the last seven days.
- **Resurfaced · 7 days** — fixes that failed post-merge verification.
- **Incident trend** — daily open, resolved, and resurfaced counts.
- **Needs attention** — approvals, Draft PRs awaiting review, and DLQ depth.
- **System health** — Postgres, Redis, SQS, and Ollama status with latency.

Health data refreshes every 30 seconds. A degraded integration is not necessarily fatal: OpsFlow can still ingest incidents while Ollama is down, but code fixes will fail until it recovers.

## Incidents list

Use `/incidents` to search by error, file, thread, or PR, and filter by project, status, and severity.

The table shows:

- severity and project;
- error class and message;
- file and line;
- occurrence count;
- incident status;
- fix / CI status;
- linked PR.

Rows open the incident detail page. The list supports cursor pagination through **Load more**.

## Incident detail

The header shows severity, status, service/environment, error location, and the available actions. The pipeline stepper tracks:

```text
Ingested → Analyzed → Patch → PR → Merged → Verified
```

The four tabs are:

### Overview

The normalized error, message, file, line, and full stack trace. Use **View source** to open the file at the incident commit on GitHub.

### Patch

The proposed unified diff, with syntax highlighting and line numbers, plus:

- static validation summary;
- `git apply` / compile / Ruff / secret-scan result;
- project test command, exit code, duration, and captured output;
- model name used to generate the patch.

A patch is never sent to GitHub until validation and project tests pass.

### Timeline

An audit feed of:

- alert ingestion and route resolution;
- patch generation and validation;
- Draft PR creation and CI status;
- approvals and rejections;
- merge and verification events;
- revert PR creation.

### Verification

The post-merge verification status, deadline, linked PR, and revert PR when applicable.

### Routing decision card

The Context sidebar shows the routing outcome captured at ingest time:

- **Target branch** — the branch used for the Draft PR.
- **Source** — `Exact match`, `Environment match`, `Fallback`, `Unmapped`, or `Not recorded`.
- **Matched route** — the CloudWatch log group, environment, and branch.

The decision is snapshotted on the incident. Changing project routing later does not retarget an in-flight incident. Legacy incidents without a snapshot display the project default branch with a notice.

## Projects

Open `/projects` to manage repository profiles and environment routing.

Each project card shows the connected repository, default target branch, route
count, test command, and effective code-fix state. Use **Add project** or
**Edit** to open the project form. The form includes the environment route table
and the fallback policy for unmatched log groups.

## Approvals

Open `/approvals` to review:

- **Remediation** — the incident is waiting for an approve/reject decision before code-fix work continues.
- **Draft PR** — a Draft PR exists and needs human review.

Actions:

1. **Approve** — allows the remediation path to continue.
2. **Reject** — marks the incident rejected and ends the remediation path; the decision is audited.
3. **Review on GitHub** — opens the Draft PR. Merge the PR on GitHub; OpsFlow does not auto-merge.

After merge, the verification worker starts the post-merge window.

## Retry a fix

Use **Retry fix** on the incident detail page when a fix failed for a recoverable reason. The UI exposes it for non-terminal incidents without a PR, including `patch_invalid`, `tests_failed`, `fix_failed`, and `queue_failed`.

CLI equivalent:

```bash
python -m app.code_fix.runner <incident_uuid>
```

Use `--force` only for deliberate operational recovery; it bypasses terminal/disabled guards but still refuses an unmapped routing decision.

## Run verification

Run one verification pass:

```bash
python -m app.verification.worker --once
```

Run continuously:

```bash
python -m app.verification.worker
```

The worker polls merged PRs, starts a verification window (`VERIFICATION_WINDOW_MINUTES`, default 15), and watches CloudWatch for the original fingerprint. If the fingerprint returns, the incident becomes `resurfaced` and a Draft revert PR is created.

## Kill switches

Open `/settings` → **Kill switches**.

Effective code fixing requires all three:

1. Environment master: `CODE_FIX_ENABLED=true`.
2. Global switch: **Global code fixes** in the UI (`code_fix.global_enabled`).
3. Project switch: **Code fixes enabled** on the project profile.

`CODE_FIX_ANALYSIS_ONLY=true` or the UI analysis-only setting still allows analysis and patch generation but blocks branches and PRs. Environment-level settings require an API restart; global and project switches apply immediately. The platform-level switch (environment master or platform `code_fix.global_enabled`) is checked at the top of each worker loop before tenant data is fetched; when active, workers pause/sleep or exit on `--once`.

## Related guides

- Configure branches per log group: [Environment Routing](./06-environment-routing.md)
- Handle failures: [Edge Cases](./07-edge-cases.md)
- Diagnose missing PRs: [Troubleshooting](./09-troubleshooting.md)
