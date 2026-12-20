# OpsFlow AI

**Zero-cost, local-first GitOps code remediation.**

OpsFlow AI ingests real application errors, resolves the deployed commit, asks a
local coding model for a minimal patch, validates it, and opens a Draft Pull
Request for human review. Retriva-AI is the first target service.

The current architecture is deliberately constrained to **$0.00 AWS spend**.
Only the messaging pipeline runs on AWS; the application, worker, database,
cache, and LLM run locally.

**Master plan:** [`PLAN.md`](./PLAN.md)

---

## Current status

| Phase | Status | Notes |
|---|---|---|
| **Phase 0** — Git safety, CODEOWNERS, kill switch | ✅ COMPLETE | Branch protection, CODEOWNERS, baseline tag, kill switch |
| **Phase 1A** — Retriva-AI observability, JSON logging, `/debug/boom` | ✅ COMPLETE & MERGED | PR [#1](https://github.com/UzairAjaz/Retriva-AI/pull/1); CI `test` + `lint` passed |
| **Phase 1B** — AWS deployment | ✅ COMPLETE | Zero-cost stack in `eu-north-1`; real CloudWatch → Lambda → SQS message verified |
| **Phase 2A** — SQS ingestion and local state | ✅ COMPLETE | Local consumer, Postgres incidents, Retriva mapping, kill switch |
| **Phase 2B** — Code-fix vertical slice | ✅ COMPLETE | Ollama patch, validation, Draft PR #4, CI passed |
| **Phase 3A** — Post-merge verification | ✅ COMPLETE | PR #12 merged and verified; live resurface/revert path still to exercise |
| **Phase 3B** — Draft revert flow | ⚠️ CODE COMPLETE | Implemented; needs a real resurfacing/CI failure to exercise |
| **Phase 3C** — Gmail notifications | ⚠️ CODE COMPLETE | `SMTP_EMAIL` / `SMTP_APP_PASSWORD` still needed |
| **Phase 3D** — Hardening | ✅ COMPLETE | Retries, restart script, healthcheck |
| **SaaS Phase 1** — Auth & multi-tenancy | ✅ COMPLETE | Signup/login, memberships, tenant settings, RLS policies, auth guard |
| **SaaS Phase 2** — Onboarding & credentials | ✅ COMPLETE | Setup wizard, encrypted AWS credentials, Help & setup page |
| **SaaS Phase 3** — Ingestion & remediation | ✅ COMPLETE | Per-tenant CloudWatch polling, cursors, per-project verification and GitHub installation IDs |
| **SaaS Phase 4** — Team & hardening | ✅ COMPLETE | Team invitations, password reset, audit log, workspace export/delete, security headers |

---

## What runs where

| Component | Location | Notes |
|---|---|---|
| Retriva-AI FastAPI service | Local Docker/Python | No ECS/Fargate |
| OpsFlow API/worker | Local Docker/Python | No ECS/Fargate |
| Ollama (`qwen2.5-coder:3b`) | Local CPU | No paid inference |
| Postgres / SQLite | Local Docker / local file | No RDS |
| Redis | Local Docker | No ElastiCache |
| Alert ingestion | AWS `eu-north-1` | CloudWatch Logs → Lambda → SQS |
| GitHub App / Draft PRs | GitHub.com | Public repo; free GitHub Actions |
| CI status | GitHub API polling | No public webhook endpoint |
| Post-merge verification | Local CloudWatch polling | No ALB/API Gateway/EventBridge |
| Secrets | Local `.env` + local key files | No Secrets Manager |

### Allowed AWS services

```text
CloudWatch Logs   (1-day retention, ERROR/CRITICAL only)
AWS Lambda        (128 MB, 30 s, reserved concurrency 1)
Amazon SQS        (alerts queue + DLQ, long polling)
```

### Banned AWS services

```text
NAT Gateway, VPC, VPC endpoints, RDS, ElastiCache, ALB/NLB,
ECS/Fargate, EC2, ECR, Secrets Manager, EventBridge, Route 53,
ACM, S3, CloudFront, API Gateway, Step Functions,
Kinesis/Firehose, any 24/7 compute or managed database
```

No service outside the allowed list may be enabled without a written cost review
and explicit approval from the card owner.

---

## Architecture

```text
Local laptop
  Retriva-AI (FastAPI + local Ollama)
    └─ JSON logs
         └─ local CloudWatch log shipper
              │
              ▼
AWS eu-north-1
  CloudWatch Logs /opsflow/retriva-api
    └─ Subscription Filter (ERROR/CRITICAL)
         └─ Lambda: opsflow-cloudwatch-forwarder
              └─ SQS: opsflow-alerts + DLQ
                   │
                   ▼
Local laptop
  OpsFlow Bot
    ├─ SQS long-poll consumer
    ├─ local SQLite/Postgres incident store
    ├─ local Redis cache/rate limiting
    ├─ local Ollama qwen2.5-coder:3b
    ├─ GitHub App → branch + Draft PR
    ├─ GitHub API polling for CI/merge
    ├─ CloudWatch polling for post-merge verification
    └─ local reports and notifications
```

Key architectural changes from the original plan:

- **No ECS/Fargate.** OpsFlow and Retriva run locally.
- **No RDS/ElastiCache.** Use local Docker services.
- **No ALB/API Gateway.** The local bot polls SQS and GitHub instead of receiving webhooks.
- **No Secrets Manager.** Use local `.env` and local GitHub App key files.
- **No NAT/VPC.** Lambda runs outside a VPC and calls SQS directly.
- **No paid AWS services.** Only CloudWatch Logs, Lambda, and SQS.

---

## Quick start

### Prerequisites

- Python 3.12+
- Docker Desktop
- Ollama
- AWS CLI configured with a least-privilege profile
- GitHub CLI authenticated

### Local dependencies

```powershell
docker compose up -d postgres redis

ollama serve
ollama pull qwen2.5-coder:3b
```

### OpsFlow setup

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Run the local API and the UI:

```powershell
.\.venv\Scripts\python.exe -m uvicorn api.main:app --host 127.0.0.1 --port 8000
cd ui
npm run dev
```

Open `http://127.0.0.1:5173` and choose **Create a workspace**. Existing
single-tenant users have no password hash yet; set one with:

```powershell
.\.venv\Scripts\python.exe -m scripts.set_password --email admin@example.com
```

See [`docs/10-auth-and-tenancy.md`](./docs/10-auth-and-tenancy.md) for the
workspace, session, and RLS model.

### SaaS ingestion worker

For projects created through the setup wizard, run the per-tenant polling
worker:

```powershell
.\.venv\Scripts\python.exe -m worker.ingestion.cloudwatch_worker
# One pass without code fixes
.\.venv\Scripts\python.exe -m worker.ingestion.cloudwatch_worker --once --skip-fix
```

See [`docs/11-ingestion-worker.md`](./docs/11-ingestion-worker.md) for cursor,
credential, and verification details.

### Legacy Phase 2A local ingestion

```powershell
docker compose up -d postgres redis
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m scripts.seed_retriva

# Process one real SQS alert and exit
.\.venv\Scripts\python.exe -m worker.consumers.alert_consumer --once

# Verify the latest local incident
.\.venv\Scripts\python.exe -m scripts.check_retriva_incident
```

With `CODE_FIX_ENABLED=false`, incidents are stored with
`status=analysis_only`; no GitHub or LLM calls are made.

### Phase 2B local code fix

Enable the local fix path only for a controlled test:

```powershell
$env:CODE_FIX_ENABLED="true"
$env:CODE_FIX_ANALYSIS_ONLY="false"
.\.venv\Scripts\python.exe -m app.code_fix.runner <incident-id>
```

The runner:

1. Fetches the file at the incident `commit_sha` through the GitHub App.
2. Generates a minimal patch with `qwen2.5-coder:3b`.
3. Validates with `git apply`, Python compile, Ruff, and a secret scan.
4. Commits to an `opsflow/fix-*` branch.
5. Opens a **Draft** PR against `main`.
6. Polls `test` and `lint` checks.

It never merges. PR #4 is the clean first vertical-slice result.

### Phase 3 verification and revert

```powershell
# Check Postgres, SQS, Ollama, GitHub App, and Gmail config
.\.venv\Scripts\python.exe -m scripts.healthcheck

# Verify all merged PRs once
.\.venv\Scripts\python.exe -m app.verification.worker --once

# Restart Retriva from main with a new commit SHA
.\scripts\restart_retriva.ps1 -Port 8001

# Send a real Gmail test notification (requires SMTP_EMAIL/SMTP_APP_PASSWORD)
.\.venv\Scripts\python.exe -m scripts.send_test_email --event pr_created
```

### Retriva target service

```powershell
git clone https://github.com/UzairAjaz/Retriva-AI.git C:\Users\RQ\Documents\Retriva-AI
cd C:\Users\RQ\Documents\Retriva-AI
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Set `ENABLE_TEST_BUG=true` only for the local staging test.

---

## Repository layout

```text
api/                    FastAPI API
app/                    LangGraph, remediation catalog, config, safety
worker/                 Local workers and SQS consumers
integrations/           AWS, GitHub, notifications, storage
ingestion/              Alert schemas and normalization
db/                     SQLAlchemy models and sessions
migrations/             Alembic migrations
deploy/aws-zero-cost/   Active CloudWatch/Lambda/SQS provisioning scripts
deploy/k8s/             Canary test manifests
docs/                   Configuration, runbooks, and phase plans
tests/                  Verification scripts
PLAN.md                 Master plan and zero-cost architecture
```

---

## Documentation

- [`PLAN.md`](./PLAN.md) — master plan, architecture, and phase tracker
- [`docs/README.md`](./docs/README.md) — full user, setup, and operations guide index
- [`docs/04-setup-guide.md`](./docs/04-setup-guide.md) — local, AWS, GitHub App, and Ollama setup
- [`docs/08-security.md`](./docs/08-security.md) — security model and hardening notes
- [`docs/10-auth-and-tenancy.md`](./docs/10-auth-and-tenancy.md) — auth, workspaces, and RLS
- [`docs/11-ingestion-worker.md`](./docs/11-ingestion-worker.md) — per-tenant CloudWatch polling
- [`docs/12-team-and-hardening.md`](./docs/12-team-and-hardening.md) — team operations and production hardening
- [`docs/13-architecture-explained.md`](./docs/13-architecture-explained.md) — plain-English architecture overview

---

## Legacy note

The original infrastructure-remediation agent under `app/`, `api/`, and
`worker/` remains in the repository, but it is not the critical path for the
zero-cost GitOps rollout. The superseded paid-stack plans and scripts were
removed during the cleanup pass; `PLAN.md` is the authoritative architecture.
