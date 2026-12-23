# OpsFlow AI — User Guide

OpsFlow AI is an autonomous, self-healing DevOps pipeline that turns production errors into evidence-backed Draft Pull Requests. It ingests structured CloudWatch logs, deduplicates incidents, asks a local coding model for a minimal patch, validates the patch in isolation, opens a Draft PR against the correct environment branch, and verifies the fix after a human merges it.

> **Repository path note:** OpsFlow's API entrypoint is `api/main.py` (`uvicorn api.main:app`), and its GitHub client is `integrations/github_app.py`. `api_server.py` is the Retriva target application, not the OpsFlow API. There is no `integrations/github_client.py` in this repository.

## Quick Start

Run the API, UI, and consumer in separate terminals. Activate the project virtual environment first.

```bash
# 1. Configure and start local state stores
cp .env.example .env && docker compose up -d postgres redis

# 2. Apply the database schema
python -m alembic upgrade head

# 3. Start the API (terminal 1)
python -m uvicorn api.main:app --host 127.0.0.1 --port 8000

# 4. Start the UI (terminal 2)
cd ui && npm install && npm run dev

# 5. Start the SQS consumer (terminal 3)
python -m worker.consumers.alert_consumer
```

The UI runs at `http://localhost:5173`. If `SQS_ALERT_QUEUE_URL` is empty, the consumer exits immediately; configure AWS first or use the signed webhook path for local testing. See [Setup Guide](./04-setup-guide.md) for the full prerequisite list.

## Table of Contents

| Guide | What it covers |
|---|---|
| [01 — Overview](./01-overview.md) | Problem, solution, and core capabilities |
| [02 — Architecture](./02-architecture.md) | End-to-end component flow and design decisions |
| [03 — Log Requirements](./03-log-requirements.md) | Required JSON fields and FastAPI logging example |
| [04 — Setup Guide](./04-setup-guide.md) | Local, AWS, GitHub App, Ollama, and first-project setup |
| [05 — Usage Guide](./05-usage-guide.md) | Dashboard, incidents, approvals, retries, verification, kill switches |
| [06 — Environment Routing](./06-environment-routing.md) | Log group → branch mapping and fallback policies |
| [07 — Edge Cases](./07-edge-cases.md) | Deduplication, rejected patches, resurfaced fixes, outages, sensitive files |
| [08 — Security](./08-security.md) | Local AI, GitHub App scope, secrets, audit logs, kill switches |
| [09 — Troubleshooting](./09-troubleshooting.md) | 404s, missing PRs, failing tests, stuck incidents, unmapped routes |
| [10 — Authentication & Tenancy](./10-auth-and-tenancy.md) | Workspaces, sessions, RLS, tenant-scoped settings |
| [11 — Ingestion Worker](./11-ingestion-worker.md) | Per-tenant CloudWatch polling, cursors, verification routing |
| [12 — Team & Hardening](./12-team-and-hardening.md) | Team invitations, password reset, audit, export/delete, security headers |
| [13 — Architecture Explained](./13-architecture-explained.md) | Simple professional overview of what OpsFlow does and how it works |
| [14 — Repository Health Agent](./14-repository-health.md) | Proactive multi-agent scans, findings UI/API, SARIF, scheduled/webhook triggers, allowlisted Draft PRs |
| [15 — Repository Health User Guide](./15-repository-health-user-guide.md) | Step-by-step guide to enabling, configuring, running, and troubleshooting the Repository Health Agent |
| [16 — Institutional Memory](./16-institutional-memory.md) | Tenant-scoped outcome memory, retrieval citations, shadow/injection rollout, postmortem drafts, API/UI |
| [17 — Profile Settings](./17-profile-settings.md) | Self-service display name and HTTPS avatar URL, initials fallback, validation/security, API/UI, tests |
| [Repository Health QA Report](../REPOSITORY_HEALTH_QA_REPORT.md) | QA evidence, test results, migration/RLS checks, browser QA, and limitations |
| [Flow Diagrams](./diagrams/README.md) | Plain-English and detailed architecture diagrams (PNG + Mermaid) |

## Core Workflow

```text
CloudWatch → Lambda → SQS → Consumer → Incident → Local Ollama → Patch Validation
   → GitHub Draft PR → Human Review/Merge → Verification Worker → Resolved / Resurfaced
```

The system deliberately stops at a **Draft PR**. OpsFlow never merges automatically.

## Requirements

- Docker with Compose
- Python 3.11+ and a project virtual environment
- Node.js 20+ for the UI
- Ollama with `qwen2.5-coder:3b`
- An AWS profile with access to CloudWatch Logs, Lambda, SQS, and IAM
- A GitHub App installed on the target repository
- PostgreSQL and Redis (provided by `docker-compose.yml`)

## Operational Safety

- Code fixes require the environment, global, and project kill switches to all be enabled.
- `CODE_FIX_ANALYSIS_ONLY=true` prevents branches and PRs.
- Every project has an environment routing table and an explicit fallback policy.
- All generated changes are validated, test-run, secret-scanned, and opened as Draft PRs for human review.
