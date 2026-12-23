# 02 — Architecture

OpsFlow is split into a thin AWS ingestion pipeline and a local control plane. AWS only moves error events; the model, database, validation, and GitHub integration run locally.

## End-to-end flow

```mermaid
flowchart LR
  App["Target app<br/>Retriva / FastAPI"] --> CW["CloudWatch Logs<br/>/opsflow/retriva-api"]
  CW --> Lambda["Lambda forwarder<br/>lambda/cloudwatch_forwarder/handler.py"]
  Lambda --> SQS["SQS alerts queue<br/>+ dead-letter queue"]
  SQS --> Consumer["worker/consumers/alert_consumer.py"]
  Consumer --> DB[("PostgreSQL<br/>incidents, routes, audit")]
  Consumer --> Ollama["Ollama<br/>qwen2.5-coder:3b"]
  Ollama --> Validate["Patch validation<br/>app/code_fix/validation.py"]
  Validate --> Tests["Disposable worktree tests<br/>app/code_fix/test_runner.py"]
  Tests --> GitHub["GitHub App<br/>integrations/github_app.py"]
  GitHub --> PR["Draft PR<br/>resolved target branch"]
  PR --> Human["Human review and merge"]
  Human --> Verify["Verification worker<br/>app/verification/worker.py"]
  Verify -->|fingerprint absent| Resolved["Resolved"]
  Verify -->|fingerprint returns| Resurfaced["Resurfaced + revert PR"]
  API["api/main.py"] --> DB
  UI["ui/src"] --> API
```

## Component breakdown

| Component | Responsibility |
|---|---|
| Target application | Emits structured JSON errors and exposes the failing endpoint. Retriva uses `api_server.py`; OpsFlow's own API is separate. |
| CloudWatch Logs | Stores structured error events; the subscription filter forwards `ERROR` and `CRITICAL`. |
| Lambda forwarder | Decodes CloudWatch payloads, normalizes records, and publishes one compact alert per error to SQS. |
| SQS | Decouples ingestion from processing and buffers alerts when the consumer is unavailable. |
| Alert consumer | Resolves the project and environment route, deduplicates, creates or updates the incident, and triggers the code fix. |
| PostgreSQL | Stores incidents, project profiles, environment routes, processed alerts, audit logs, and verification state. |
| Ollama | Generates a minimal patch from the exact file context at the incident commit. |
| Patch validator | Checks path policy, diff size, secret patterns, `git apply`, `py_compile`, and Ruff. |
| Test runner | Applies the patch to a disposable git worktree and runs the project's configured test command. |
| GitHub App | Creates blobs, trees, commits, branches, and Draft PRs using a short-lived installation token. |
| Verification worker | Polls merged PRs, watches the original fingerprint in CloudWatch, and marks the incident resolved or resurfaced. |
| OpsFlow API + UI | Provides dashboard, incident detail, approvals, settings, kill switches, and routing configuration. |

## Why these choices

### SQS instead of direct Lambda → API

- **Decoupling:** CloudWatch ingestion stays healthy when the local consumer is offline or restarting.
- **Retry semantics:** A failed handler leaves the message invisible until the visibility timeout expires, then SQS redelivers it.
- **Retention:** The alerts queue is configured with 4-day retention (`345600` seconds). The DLQ is configured with 14-day retention (`1209600` seconds), visibility timeout 900 seconds, long polling, and a redrive policy after 5 receives. See `deploy/aws-zero-cost/01-sqs.sh`.
- **No public webhook required:** The local consumer uses long polling, so no inbound API endpoint or load balancer is needed for ingestion.

### Local AI instead of a hosted model

- **Privacy:** Error context, stack traces, and source snippets are sent to `OLLAMA_BASE_URL` (default `http://localhost:11434`), not to a third party.
- **Cost:** The default zero-cost stack uses a local CPU model (`qwen2.5-coder:3b`).
- **Determinism:** `temperature=0` and a constrained JSON patch contract reduce variance.

### Draft PR instead of auto-merge

- **Safety:** A human reviews every patch, test result, and diff before merge.
- **Auditability:** The PR contains the incident ID, error context, validation results, and test output.
- **Reversibility:** A failed CI run or post-merge resurfacing can produce a Draft revert PR.

### Per-tenant CloudWatch polling

SaaS projects use `cloudwatch_poll`: a local worker assumes the project's IAM
role (or uses its encrypted access key), reads `FilterLogEvents`, and feeds the
existing incident pipeline. A cursor per environment route prevents repeated
reads. The legacy single-account Lambda → SQS path remains available as
`legacy_sqs`. See [Ingestion Worker](./11-ingestion-worker.md).

### Polling instead of a GitHub webhook

The code-fix runner polls the fix commit's check runs (`integrations/github_app.py`), and the verification worker polls merged PRs and CloudWatch. This avoids exposing a public webhook endpoint and keeps the zero-cost deployment small.

### Institutional Memory & Self-Improving Remediation

A tenant-scoped memory layer lives in `app/agents/runtime/memory.py` and `postmortem.py`. Incidents, fixes, verification/resurface/revert outcomes, health findings, human feedback, and postmortems are ingested (redacted, embedded, deduplicated) into `memory_entries`/`memory_links` (forced RLS + pgvector HNSW). Retrieval combines vector similarity with lexical/metadata matching, outcome-score weighting, recency, and project/service boosts; retrieval decisions are recorded in `memory_retrievals` for citations. By default memory runs in **shadow mode** (recorded but not injected); when enabled, a bounded, clearly delimited `<reference_memory>` block is injected into reactive patch generation and proactive health LLM review with strict prompt-injection warnings. Outcomes and feedback update memory scores; postmortem drafts are generated with strict structured LLM guardrails plus deterministic fallback. Memory ingestion runs asynchronously on the dedicated RQ `memory` queue, with fail-soft hooks and a backfill CLI. See [Institutional Memory](./16-institutional-memory.md).

### Proactive Repository Health Agent

A separate multi-agent pipeline lives under `app/agents/` (shared runtime in `app/agents/runtime/`, built-in agents in `app/agents/health/`). It snapshots a project repository (local git preferred, GitHub tree/blob fallback), runs deterministic scanners (Python AST, secret patterns, security patterns, dependency manifests, test-gap heuristics) and optional bounded Ollama review, persists deduplicated tenant-scoped findings (`health_scans`, `health_findings`, `health_llm_cache` with forced RLS), and exposes them through `/api/v1/repository-health` and the **Repository health** UI page. Scans can be triggered manually, by the scheduler worker, or by the signed GitHub push webhook; the dedicated RQ `health` queue keeps scans from blocking incident jobs. Allowlisted deterministic fixes (currently unused imports) can open Draft PRs after validation and disposable-worktree tests. See [Repository Health Agent](./14-repository-health.md).

## Distributed tracing

OpenTelemetry spans connect the event-driven lifecycle: API/webhook or CloudWatch
ingestion, Lambda forwarding, SQS consumption, incident graph and LLM calls,
GitHub API operations, sandbox/tests, verification, and revert. W3C
`traceparent`/`tracestate` travel through SQS message attributes and RQ job
kwargs; CloudWatch polling copies trace context into its worker threads. JSON
logs include active `trace_id`/`span_id` while the legacy application `trace_id`
field remains available when tracing is disabled. Configure with `OTEL_ENABLED`,
`OTEL_EXPORTER` (`memory`, `console`, `otlp`), `OTEL_ENDPOINT`, and
`OTEL_SERVICE_NAME`; the OTLP HTTP exporter is recommended for self-hosted
collectors.

## State ownership

- **SQS** is transient transport, not the source of truth.
- **PostgreSQL** is the source of truth for incidents, routes, approvals, and audit history.
- **GitHub** is the source of truth for branches, commits, PR state, and CI checks.
- **CloudWatch** is the source of truth for production error evidence used by verification.

## Related guides

- Required event contract: [Log Requirements](./03-log-requirements.md)
- Route resolution: [Environment Routing](./06-environment-routing.md)
- Failure handling: [Edge Cases](./07-edge-cases.md)
