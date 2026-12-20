# 13 — OpsFlow AI: Architecture Explained

## What OpsFlow AI Is

OpsFlow AI is an operations copilot for software teams. It watches production applications for real errors, opens an incident for each distinct problem, asks a local AI coding model to propose a minimal fix, tests that fix, and prepares a **Draft Pull Request** for an engineer to review.

OpsFlow does not replace engineers. It reduces the time between “something broke” and “here is a reviewable fix with evidence,” while keeping a human in control of every code change.

## The Problem It Solves

When a production error occurs, engineers usually have to:

- notice the alert;
- find the relevant logs;
- identify the failing service, file, line, and deployed commit;
- decide which branch the fix should target;
- reproduce the issue and write a patch;
- run tests and checks;
- verify the fix after release.

That work is repetitive, slow, and easy to get wrong — especially when multiple services, environments, and workspaces are involved.

## What OpsFlow Does

For each production error, OpsFlow:

1. **Captures the error** from CloudWatch Logs.
2. **Creates a deduplicated incident** with the service, environment, file, line, commit, and a timeline.
3. **Chooses the correct target branch** from the project’s environment routing.
4. **Generates a local AI patch** using the exact file at the deployed commit.
5. **Validates and tests the patch** in isolation.
6. **Opens a Draft PR** against the resolved branch and reports CI status.
7. **Waits for a human** to review, approve, and merge.
8. **Watches after merge** for the same error fingerprint.
9. If the error returns, marks the incident as **resurfaced** and prepares a Draft revert PR.

The output is a clear evidence chain: error → incident → proposed patch → validation → Draft PR → human decision → post-merge verification.

## The Architecture in One View

OpsFlow is intentionally split into two parts:

### 1. A thin AWS ingestion edge

AWS is used only to capture and transport error events:

```text
Target application
  → CloudWatch Logs
    → subscription filter
      → Lambda forwarder
        → SQS alerts queue (+ DLQ)
```

This layer is small, low-cost, and decoupled. SQS buffers alerts when the local OpsFlow process is offline, and a dead-letter queue catches repeated failures.

### 2. A local OpsFlow control plane

The intelligence and state live locally:

```text
React UI  ↔  FastAPI API  ↔  PostgreSQL / Redis
                         ↕
              Local workers, AI, GitHub App
```

The local control plane contains:

- the operator UI: Dashboard, Incidents, Approvals, Projects, Settings, Team, Audit, and Help;
- the API: authentication, roles, tenant scoping, validation, audit, and workspace controls;
- PostgreSQL: the source of truth for incidents, projects, routes, users, audit history, and verification state;
- Redis: cache, rate limits, and background job queues;
- local workers: ingestion, alert consumption, code fixes, notification, and verification;
- Ollama: local code model (`qwen2.5-coder:3b`);
- the GitHub App integration: reading source and creating Draft PRs.

## Two Supported Ingestion Paths

OpsFlow supports both a legacy single-account path and a per-tenant path.

### Path A — `legacy_sqs`

This is the existing CloudWatch → Lambda → SQS route.

```text
Application → CloudWatch Logs → Lambda forwarder → SQS → alert consumer → incident
```

A local consumer long-polls SQS. It validates and deduplicates messages, creates the incident, and optionally starts the remediation pipeline.

### Path B — `cloudwatch_poll`

This is the SaaS per-project route.

```text
Project log group → CloudWatch polling worker → project AWS credential
                         → incident / cursor / processed alert
```

Each project has its own environment route, AWS credential, and ingestion cursor. The worker reads only new events, handles duplicates, and records its progress per route. A local-only platform fallback exists for development; it is rejected in production.

## The Remediation Flow

Once an incident exists, the remediation pipeline runs like this:

1. **Resolve context** — project mapping, target branch, commit SHA, file path, and kill-switch state.
2. **Read source** — the GitHub App fetches the exact file at the deployed commit.
3. **Generate patch** — the local Ollama model proposes a minimal change.
4. **Validate patch** — path policy, diff size, secret scan, `git apply`, Python compile, and Ruff.
5. **Run tests** — apply the patch in a disposable git worktree and run the project’s configured test command.
6. **Publish** — create a branch and Draft PR through the GitHub App.
7. **Poll CI** — check required GitHub Actions checks (`test`, `lint`) and update the incident.
8. **Notify** — record audit events and send available notifications.

## The Human and Verification Loop

OpsFlow never merges a PR and never deploys code.

An engineer reviews the Draft PR on GitHub. After the engineer merges it, the verification worker:

- detects the merged PR;
- records the merge time and merge commit;
- watches the original CloudWatch log group for the incident’s error fingerprint;
- marks the incident **resolved** if the error does not return before the verification window ends;
- marks it **resurfaced** and opens a Draft revert PR if the error returns.

The default verification window is configurable.

## Safety and Trust Model

OpsFlow is designed to automate preparation, not decision-making.

| Control | Purpose |
|---|---|
| Draft PR only | No automatic merge or deployment |
| Three kill-switch layers | Environment, global, and per-project controls |
| Local AI | Source and error context stay on the local host |
| Patch validation | Rejects unsafe, invalid, or secret-bearing changes |
| Disposable tests | Runs project tests away from the working tree |
| Environment routing | Targets the branch tied to the source environment |
| Tenant isolation | Workspace-scoped data access with PostgreSQL row-level security |
| Encrypted credentials | AWS credentials protected with AES-256-GCM |
| Audit trail | Records ingestion, routing, fixes, approvals, team actions, and verification |
| Production hardening | Secure cookies, no dev auth, no platform fallback, security headers |

## What OpsFlow Does Not Do

- It does not merge Pull Requests.
- It does not deploy fixes.
- It does not bypass disabled kill switches.
- It does not send source code to a public AI provider when configured with local Ollama.
- It does not silently hide a rejected or failed fix.
- It does not treat an AI-generated patch as trusted until it passes validation, tests, and CI.

## Multi-Tenant Workspace Model

Each workspace has:

- its own members and roles (`owner`, `admin`, `approver`, `responder`, `viewer`);
- its own projects, routes, incidents, settings, credentials, and audit history;
- tenant-scoped queries and database RLS policies;
- optional per-workspace AWS credentials and GitHub installation IDs.

This makes OpsFlow suitable for a shared demo environment as well as a multi-team SaaS deployment.

## Who Uses It

- **Engineers and responders** use the incident workspace to understand errors, review patches, and verify fixes.
- **Approvers and senior leads** review the evidence chain and decide whether a Draft PR should proceed.
- **Workspace owners and admins** manage projects, routes, credentials, team access, and audit history.
- **Viewers** observe the pipeline and dashboards without changing production settings.

## Summary

OpsFlow AI is a human-in-the-loop remediation platform:

> **Observe an error → understand it → draft a tested fix → ask a human → verify the outcome.**

AWS provides a thin, reliable event transport. The local control plane holds the state, AI, safety checks, and operator experience. Engineers keep the final say.

## Diagrams

- [Plain-English flow](./diagrams/01-simple-flow.png) — [source](./diagrams/01-simple-flow.md)
- [Detailed architecture flow](./diagrams/02-architecture-flow.png) — [source](./diagrams/02-architecture-flow.md)
- [Technical architecture reference](./02-architecture.md)
