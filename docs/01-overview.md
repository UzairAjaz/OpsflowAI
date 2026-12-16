# 01 — Overview

OpsFlow AI reduces the time between a production error and a reviewable fix. It is designed for teams that want automation without losing control: the model proposes a patch, the platform validates it, and a human makes the final merge decision.

## The problem

- **Manual debugging is slow.** Engineers correlate alerts, logs, commits, and repositories by hand.
- **Alert fatigue hides real failures.** Repeated stack traces and storm events drown out new incidents.
- **Environment routing is error-prone.** A production error must not open a PR against `main` when the service is deployed from `staging`.
- **Autonomous remediation is risky.** Unreviewed AI changes can break builds, leak secrets, or modify the wrong files.

## The solution

OpsFlow AI builds an evidence chain for each incident:

1. Structured JSON logs identify the service, environment, file, line, and commit.
2. CloudWatch forwards error events through Lambda to SQS.
3. The consumer creates a deduplicated incident and snapshots the routing decision.
4. A local model proposes a minimal patch using the exact file content at the deployed commit.
5. The patch is validated, secret-scanned, and tested in a disposable worktree.
6. OpsFlow opens a draft PR against the routed target branch.
7. A human reviews and merges.
8. The verification worker watches for the original fingerprint after merge.
9. If the error returns, OpsFlow marks the incident resurfaced and opens a revert PR.

## Key features

| Feature | Implementation | Why it matters |
|---|---|---|
| Local AI | `app/code_fix/llm.py`, Ollama `qwen2.5-coder:3b` | Source code and error context stay local |
| Environment routing | `app/routing/resolver.py`, `project_environment_routes` | Selects the PR base branch from the source log group |
| Deduplication | `ingestion/code_alerts.py`, `ingestion/code_alert_schema.py` | Collapses repeated errors into one incident |
| Isolated validation | `app/code_fix/validation.py` | Rejects path escapes, secret-like content, large diffs, compile/lint failures |
| Project tests | `app/code_fix/test_runner.py` | Runs the configured test command in a disposable git worktree |
| Draft PRs | `integrations/github_app.py` | No auto-merge; every change is reviewable |
| Verification loop | `app/verification/service.py` | Confirms resolution or triggers a revert PR on resurfacing |
| Kill switches | `app/code_fix/kill_switch.py` | Environment, global, and per-project controls |
| Audit trail | `audit_logs` table, incident timeline | Records every routing, fix, approval, and verification action |

## Human-in-the-loop boundaries

OpsFlow always requires a human to:

- review and merge the Draft PR;
- decide when an incident is rejected;
- resolve an unmapped routing decision when the project fallback is `manual_review`;
- investigate `analysis_only` incidents.

## What OpsFlow does not do

- It does not merge PRs.
- It does not deploy the fix.
- It does not silently bypass a disabled kill switch.
- It does not send code to a public model provider when configured with local Ollama.

## Next

- Understand the end-to-end topology: [Architecture](./02-architecture.md)
- Make your service log correctly: [Log Requirements](./03-log-requirements.md)
- Configure routing: [Environment Routing](./06-environment-routing.md)
