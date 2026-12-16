# 02 — OpsFlow AI: Detailed Architecture Flow

![OpsFlow AI architecture flow](./02-architecture-flow.png)

## Mermaid source

```mermaid
flowchart TB
  subgraph PEOPLE["People and interfaces"]
    Engineer["Engineer / Approver"]
    Admin["Owner / Admin / Viewer"]
    UI["React UI<br/>Dashboard · Incidents · Approvals · Projects · Settings · Team · Audit · Help"]
  end

  subgraph INGEST["Error ingestion"]
    App["Target application<br/>Retriva / FastAPI"]
    CW["CloudWatch Logs<br/>/opsflow/retriva-api or project log group"]
    Filter["Subscription filter<br/>ERROR / CRITICAL"]
    Lambda["Lambda forwarder<br/>opsflow-cloudwatch-forwarder"]
    SQS["SQS alerts queue<br/>+ DLQ (5 receives)"]
    Consumer["Alert consumer<br/>worker.consumers.alert_consumer"]
    Poller["CloudWatch polling worker<br/>worker.ingestion.cloudwatch_worker"]
    Webhook["Optional signed alert webhook<br/>POST /api/v1/webhooks/alert (HMAC)"]
    Ingest["Core ingestion and dedupe<br/>ingest_code_alert()<br/>project mapping · route snapshot · fingerprint"]
  end

  subgraph CONTROL["Local control plane"]
    API["FastAPI API<br/>api/main.py<br/>auth · RBAC · tenant scope · RLS · security headers"]
    DB[("PostgreSQL<br/>tenants · memberships · projects · routes<br/>incidents · processed alerts · audit · credentials · cursors")]
    Redis[("Redis<br/>cache · rate limits · RQ queue")]
    RQ["RQ worker<br/>worker.main / worker.tasks"]
    Vault["Project credential vault<br/>AES-256-GCM · IAM role + ExternalId preferred"]
  end

  subgraph REMEDIATION["AI remediation"]
    Runner["Code fix runner<br/>app/code_fix/runner.py"]
    Switches["Kill switches<br/>environment · global · project"]
    GHRead["GitHub App<br/>read file at deployed commit"]
    Ollama["Ollama (local)<br/>qwen2.5-coder:3b"]
    Validate["Patch validation<br/>path policy · diff size · secret scan<br/>git apply · py_compile · Ruff"]
    Tests["Disposable git worktree<br/>project test command"]
    GHPublish["GitHub App<br/>branch + commit + Draft PR<br/>against resolved target branch"]
    CI["GitHub Actions CI<br/>test + lint polling"]
  end

  subgraph VERIFY["Human review and verification"]
    Human["Engineer reviews and merges<br/>OpsFlow never merges or deploys"]
    VerifyWorker["Verification worker<br/>app/verification/worker.py<br/>polls merged PRs"]
    CWVerify["CloudWatch FilterLogEvents<br/>incident log group + project credential"]
    Compare["Fingerprint comparison<br/>verification window"]
    Resolved["Resolved"]
    Resurfaced["Resurfaced<br/>Draft revert PR"]
    Notify["Notifications<br/>Slack · Email · Console"]
  end

  Engineer --> UI
  Admin --> UI
  UI <--> API
  API --> DB
  API --> Redis
  API --> RQ
  RQ --> Runner
  API --> Vault
  Vault --> Poller

  App --> CW --> Filter --> Lambda --> SQS --> Consumer --> Ingest
  Poller --> Ingest
  Webhook --> API
  Ingest --> DB
  Ingest --> Runner
  Runner --> Switches
  Runner --> GHRead --> Ollama --> Validate --> Tests --> GHPublish --> CI
  CI --> DB
  GHPublish --> Human
  Human --> VerifyWorker
  VerifyWorker --> DB
  VerifyWorker --> CWVerify --> Compare
  Compare -->|no error after window| Resolved
  Compare -->|error fingerprint returns| Resurfaced
  Compare --> Notify
  Resolved --> DB
  Resurfaced --> DB
```

## Component detail

| Layer | Components | Responsibility |
|---|---|---|
| Interfaces | React UI, FastAPI API | Operator experience, auth, approvals, projects, team, audit, settings |
| Thing that breaks | Target application | Emits structured JSON errors with service, commit, file, line, and message |
| Thin AWS edge | CloudWatch Logs, subscription filter, Lambda forwarder, SQS + DLQ | Capture, filter, normalize, buffer, and deliver error alerts |
| Tenant polling | `cloudwatch_poll` worker, ingestion cursors | Per-project CloudWatch reads with cursor and dedupe when using the SaaS route |
| Ingestion core | `ingest_code_alert()` | Resolve project and environment route, dedupe, snapshot target branch, create incident, write audit |
| State | PostgreSQL, Redis | Source of truth for incidents/tenancy/audit; cache, rate limits, and queues |
| Local AI | Ollama, code fix runner | Generate a minimal patch from the exact deployed file context |
| Validation | Patch validator, disposable worktree | Reject unsafe patches, run compile/lint/secret checks, run project tests |
| GitHub delivery | GitHub App | Read source, create branch/commit, open Draft PR, poll CI checks |
| Human control | Engineer, approval queue, Draft PR review | Final merge decision; explicit refusal to auto-merge |
| Verification | Verification worker, CloudWatch, GitHub polling | Watch for recurrence after merge; resolve or open a revert Draft PR |
| Security | RLS, tenant context, AES-256-GCM credentials, hashed tokens, kill switches | Strict workspace isolation and safe-by-default remediation |
