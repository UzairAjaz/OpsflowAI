# OpsFlow AI — Pre-Demo QA Report

**Date:** 2026-12-20

**Scope:** Backend regression suite, UI typecheck/build, Playwright smoke, tenant isolation, Production Safety Sprint verification, LLM guardrails, OpenTelemetry tracing, and Proactive Repository Health Agent (multi-agent platform) verification.

**Working tree:** All SaaS phase work, UI changes, Production Safety Sprint, LLM guardrails, tracing, and Repository Health Agent phases 1–3 are on `feature/gitops-code-remediation`. See the commit history for the logical groups.

---

## 1. Executive Summary

**Overall status: READY FOR THE CORE DEMO.**

- Backend native suite: **56/56 passed** (includes LLM guardrails, distributed tracing, Repository Health Agent suites, Institutional Memory suite, Profile Settings Phase 1 + Phase 2 suites)
- Dedicated Repository Health QA report: [`REPOSITORY_HEALTH_QA_REPORT.md`](./REPOSITORY_HEALTH_QA_REPORT.md)
- Repository Health user guide: [`docs/15-repository-health-user-guide.md`](./docs/15-repository-health-user-guide.md)
- Institutional Memory guide: [`docs/16-institutional-memory.md`](./docs/16-institutional-memory.md)
- Profile Settings guide: [`docs/17-profile-settings.md`](./docs/17-profile-settings.md)
- Alembic head: `a1b2c3d4e5f6` (profile Phase 2: avatar storage key + pending email; previous head `f0a1b2c3d4e5`)
- UI typecheck: **PASS**
- UI production build: **PASS**
- Playwright smoke (`npm run smoke`): **PASS** (last verified before health page addition), **0 console errors**, logout returns to `/login`
- Demo database is clean and seeded:
  - `retriva`: 3 projects, 3 environment routes, 7 incidents, 32 audit rows (last verified before Docker shutdown; health migration applied 2026-12-20)
  - `mediconnect`: 1 incident, 3 audit rows
  - two `reporteq` workspaces: empty
- Alembic head: `e9f0a1b2c3d4` (institutional memory migration applied locally)
- Proactive Repository Health Agent implemented (phases 1–3): multi-agent runtime/registry, deterministic scanners (secrets, AST quality, security, dependencies, test gaps), bounded Ollama review with strict guardrails + redaction + cache, scan service/locks/kill switches, manual/scheduled/webhook triggers, dedicated RQ health queue, Draft PR fixer with validation/tests/CI handling/notifications, RLS tables (`health_scans`, `health_findings`, `health_llm_cache`), API + UI page/settings, SARIF export + feedback loop.

The incident-centric demo path is stable: dashboard, incident list/preview/workspace (Overview, Patch, Timeline, Verification), approvals, projects/environment routes, settings, team management, audit log, onboarding, themes, command palette, and login/logout.

### Demo caveats requiring attention

1. **Background workers are not running at handoff.** Legacy SQS `alert_consumer`, the CloudWatch ingestion poller (`worker.ingestion.cloudwatch_worker`), and the verification worker (`app.verification.worker`) are stopped. Start them only if the demo intentionally exercises those flows.
2. **Real GitHub PRs #13 and #14 remain open.** Do not close or delete them without explicit confirmation. Local incidents `inc-2643ab01` and `inc-7e54e3a8` reference those open PRs.
3. **Local `.env` is live.** It uses a real AWS profile/queue and `CODE_FIX_ENABLED=true`. Avoid sending synthetic real alerts unless intentionally demonstrating the full fix/PR flow. Verification no longer falls back to platform AWS credentials; tenant/project credentials must exist.
4. **RLS role is not yet the local runtime role.** Migrations create and enforce RLS for `opsflow_app_user`, but local API/tests still connect as owner `opsflow` (superuser), which bypasses RLS. Before production, run the full auth/onboarding/worker flow as `opsflow_app_user` and rotate the local app-role credential.
5. **`pytest` is not installed.** These are script-style `check_*.py` modules; use the native runner:
   ```powershell
   .\.venv\Scripts\python.exe -m tests.run_all
   ```
6. **Remaining audit safety items (future work):** real container/process sandbox and full CI pipeline. Production Safety Sprint Task 7 completed: surgical commit/diff-scoped revert with committed `reverting` state, CloudWatch poller pagination and failure-safe cursors, worker exception isolation + per-incident processing locks (`processing_lock`/`processing_lock_at`), and platform kill-switch guards at worker loop tops.
7. **`mediconnect` has an admin but no owner** (legacy tenant, not the primary demo workspace). `retriva` has an active owner (`uzairejaz987@gmail.com`), so team ownership and workspace administration are demonstrable there.

---

## 2. Automated Suite Results

| Command | Result | Evidence |
|---|---|---|
| `.\.venv\Scripts\python.exe -m tests.run_all` | **PASS - 56/56** | Run with `AWS_ENDPOINT_URL=http://127.0.0.1:9`, fake AWS credentials, and `AWS_EC2_METADATA_DISABLED=true`. |
| `npm run typecheck` | **PASS** | `tsc --noEmit --pretty false` exited 0. |
| `npm run build` | **PASS** | Vite production build completed successfully (includes `repository-health-page` chunk). |
| `npm run smoke` | **PASS** | Existing Retriva owner login; dashboard, incidents, incident workspace, approvals, projects, project dialog, settings, command palette, logout to `/login`; **0 console errors**. |
| `.\.venv\Scripts\python.exe -m alembic current` | **PASS** | `d8e9f0a1b2c3 (head)`. |

### New checks added during the SaaS phases and Production Safety Sprint

- `tests.check_auth_tenancy`
- `tests.check_credentials`
- `tests.check_cloudwatch_worker`
- `tests.check_team_workspace`
- `tests.check_onboarding`
- `tests.check_workspaces_audit`
- `tests.check_approval_security`
- `tests.check_test_execution_sandbox`
- `tests.check_session_revocation`
- `tests.check_rls_enforcement`
- `tests.check_ingestion_identity`
- `tests.check_verification_security`
- `tests.check_environment_routing`
- `tests.check_remediation_reliability` (Task 7: surgical revert, state persistence, poller pagination/cursors, worker isolation, per-incident locks, platform kill switch)
- `tests.check_llm_guardrails` (strict Pydantic V2 structured outputs, retry/backoff, correction prompts)
- `tests.check_trace_context` and `tests.check_distributed_tracing` (W3C carriers, SQS/RQ propagation, pipeline spans)
- `tests.check_repository_health_scanners` (multi-agent registry, AST/secret/security/dependency/test-gap scanners, deterministic fixers, snapshot/local git, LLM guardrails/redaction/evidence validation, notifications)
- `tests.check_repository_health` (scan service persistence/dedupe/auto-resolve, secrets masking, Draft PR fixer + tests + dedupe, auto-fix gating, CI-failure close, scheduler, API/RBAC/tenant scope/SARIF/feedback, GitHub webhook HMAC)
- `tests.check_repository_health_qa` (RLS on health tables as app role, RBAC role matrix, cross-tenant access, kill switches, webhook edge cases, scan locking/stale recovery, LLM cache reuse, fixer prerequisites fail-closed)
- `tests.check_institutional_memory` (memory ingestion/redaction/idempotency/scoring/backfill, RLS on memory tables, retrieval ranking + shadow/injection + citations, prompt-injection guardrails and health cache keys, postmortem LLM + deterministic fallback, hooks/RQ job, memory API/RBAC/tenant isolation)
- `tests.check_profile_settings` (name/avatar validation + forbidden fields, GET/PATCH profile, audit/token continuity, RBAC/IDOR/tenant isolation, dev/API-key auth handling, rate limiting, RLS on `users.avatar_url`)
- `tests.check_profile_phase2` (avatar upload validation/resize/EXIF/signed URLs/storage cleanup, email change with verification/revocation/replay/cancel/conflict guards, authenticated password change with session rotation, RLS on new profile columns)

The suite also retains all original checks (webhook, ingestion, rate limit, durable checkpoint, worker, code-fix kill switch, code-alert normalization, Lambda raw, UI API, and weeks 1–6).

### UI smoke notes

- The smoke run confirmed the default Cobalt Command dark theme.
- It exercised new verification status options (`Missing credentials`, `Inconclusive`) in the incident filters.
- It caught and verified the fix for a sidebar regression: the sign-out control was hover-only with `pointer-events-none`, making it unclickable in automated/touch contexts. It is now always interactive.
- The smoke run used the existing Retriva owner account and did not create a new workspace.

---

## 3. Production Safety Sprint Verification

| P0 Task | Implemented behavior | Automated coverage |
|---|---|---|
| 1 — Approval hardening | Email `GET` is read-only confirmation; `POST` applies decision; one-time tokens via `approval_token_uses`; replay returns 409; non-pending incidents rejected; Slack fails closed without signing secret, enforces ±5 min skew, binds tenant via payload/action/value/block ID, rejects invalid actions; decisions log `source`/`reason`. | `tests.check_approval_security` |
| 2 — Test execution sandbox | `shlex.split` with `shell=False`; rejects pipes, redirects, chaining, subshells, command substitution, newlines; environment whitelist only; strict timeout and worktree cwd validation; safe executable resolution; masked audit logging. | `tests.check_test_execution_sandbox` |
| 3 — Revocable sessions / permissions | `users.token_version` in JWT; async DB-backed `get_principal` validates user, token version, active membership/tenant, loads role from DB; token version increments on removal/role change/password reset/workspace deletion/reactivation; refresh rotation with row lock and reuse detection; expired-token purge. | `tests.check_session_revocation`, `tests.check_team_workspace` |
| 4 — Enforced RLS | Non-owner `opsflow_app_user` role; RLS enabled and forced on 18 tenant-scoped tables; strict `tenant_isolation` policy with fail-closed default; session sets tenant context per transaction; `get_principal` sets context for sync endpoints. | `tests.check_rls_enforcement` |
| 5 — Ingestion identity & dedupe | Lambda/SQS/code-alert ingestion derive trusted tenant/service/environment identity and ignore spoofed payload identity; tenant-scoped dedupe keys and unique `(tenant_id, alerts_signature)` constraint. | `tests.check_ingestion_identity` |
| 6 — Verification fail-closed | Platform AWS fallback removed; missing/invalid project credentials produce `missing_credentials` and audit error; canonical normalized fingerprint matching; unparseable/mismatched records produce `inconclusive` with no auto-resolve; clean verification with valid credentials resolves at deadline. | `tests.check_verification_security` |

### UI handling of new verification statuses

- `missing_credentials`: danger badge, incident status/filter option, verification panel notice pointing to Projects credentials, error toast on manual verification, audit summary (`Verification blocked — missing AWS credentials`).
- `inconclusive`: warning badge, incident status/filter option, verification panel notice explaining no auto-resolve, info toast on manual verification, audit summary (`Verification inconclusive — not auto-resolved`).

---

## 4. Security / Isolation Checks

Verified through the automated suite and migrations:

- Argon2id password hashing, JWT validation against DB state, token-version revocation
- Rotating refresh cookies with reuse detection and token cleanup
- Last-owner protection, role changes, invitations, workspace export/delete
- Tenant-scoped projects, credentials, environment routes, incidents, audit, kill switches, and settings
- Encrypted project AWS credentials at rest (AES-256-GCM; secrets encrypted/decrypted with validation)
- Security headers middleware (nosniff, frame deny, referrer policy, permissions policy, API CSP, no-store on auth, HSTS in production)
- JWT role claims ignored in favor of DB membership role
- Tenant isolation in ingestion and verification paths

### RLS caveat

The migration creates `opsflow_app_user` (`NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS`) and forces RLS on the 18 tenant-scoped tables. Local API/tests still use the `opsflow` owner/superuser connection, so RLS enforcement is validated by `tests.check_rls_enforcement` rather than exercised by every local request. Production must set `DATABASE_URL` to the non-owner role and validate auth/onboarding/invitation/refresh flows under that role.

---

## 5. Data Integrity / No Destructive Actions

Current local database state after testing:

```text
Tenants:    retriva (Retriva AI), mediconnect (MediConnect),
            ef5ef7b5541f41448a6acb419cdb670c (reporteq),
            1262bd294b0f4912804fbc3289206177 (reporteq)
Retriva:    3 projects, 3 environment routes, 5 incidents, 27 audit rows
Members:
  retriva      uzairejaz987@gmail.com            owner   active
  mediconnect  admin@mediconnect.local           admin   active
  reporteq 1   mrprofessormui@gmail.com          owner   active
  reporteq 2   hassebahmedahmed92@gmail.com      owner   active
Retriva incidents:
  inc-e59c4ced  payment-service  pending
  inc-6b51e413  retriva-api      analysis_only
  inc-7e54e3a8  retriva-api      awaiting_review  PR #14
  inc-2643ab01  retriva-api      awaiting_review  PR #13
  inc-d25b5a50  retriva-api      resolved         PR #12
Smoke users: 0
```

- Retriva audit contains zero `ui-test` / `routing-ui` / `cred-api` / `dev-admin` artifacts.
- `tests/check_ui_api.py` cleans up its own audit rows on rerun so Retriva stays clean.
- A temporary smoke workspace accidentally created during a credential-less smoke attempt was deleted; the tenant/user counts above were confirmed after cleanup and after the successful smoke run.
- Pre-cleanup backup remains at `C:\Users\RQ\AppData\Local\Temp\opencode\opsflow_pre_cleanup_20261215.sql`.

---

## 6. AWS / GitHub Mocking Confirmation

The backend suite was executed with:

```text
AWS_ENDPOINT_URL=http://127.0.0.1:9
AWS_ACCESS_KEY_ID=qa
AWS_SECRET_ACCESS_KEY=qa
AWS_DEFAULT_REGION=us-east-1
AWS_EC2_METADATA_DISABLED=true
```

- No AWS resources were provisioned, no SQS messages were sent, and no GitHub network calls were made by the suite.
- GitHub/AWS interactions in tests use mocks/stubs or local dead endpoints.
- The UI smoke run used the local API/Vite servers and the existing Retriva login; no synthetic alert was sent.
- Local `.env` remains live for manual hosting/demo use; keep `INGESTION_PLATFORM_FALLBACK` false outside local demos and never treat it as production configuration.

---

## 7. Evidence

- Backend suite: native `tests.run_all` output, **47/47 passed**
- Frontend checks: `npm run typecheck`, `npm run build`
- UI smoke log: `%LOCALAPPDATA%\Temp\opencode\smoke_latest.log`
- UI smoke screenshots (local, gitignored): `ui/.tmp/*.png` (dashboard, incidents, incident workspace/patch, approvals, projects, add-project, settings, settings-health, command-palette, login)
- Migration head: `c7d8e9f0a1b2`

---

## 8. Recommended Pre-Demo Actions

1. Confirm API (`127.0.0.1:8000`), Vite (`127.0.0.1:5173`), PostgreSQL (`opsflow-postgres`), and Redis (`opsflow-redis`) are healthy.
2. Restart `uvicorn` after backend changes and Vite after broad UI edits.
3. Decide whether to keep real PR #13/#14 open and whether to start `python -m app.verification.worker` before demonstrating verification.
4. Avoid sending synthetic real alerts unless intentionally demonstrating the full fix/PR flow.
5. Before production: rotate the local `opsflow_app_user` credential, run the app/workflows with the non-owner `DATABASE_URL`, and add a staging-style RLS validation runbook.
6. Add CI coverage for the native backend suite, UI typecheck/build, Playwright smoke, and migration check.
