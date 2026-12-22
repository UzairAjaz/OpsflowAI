# Repository Health Agent — QA Report

**Date:** 2026-12-22  
**Branch:** `feature/gitops-code-remediation` (PR #1)  
**Implementation baseline:** `7e69ea9` `feat(agents): add proactive repository health agent and multi-agent runtime` plus QA/docs follow-up commit on the same branch  
**Scope:** Proactive Repository Health Agent (Phases 1–3): multi-agent runtime/registry, deterministic scanners, secrets handling, optional LLM review + cache, scan service/lifecycle/locks, Draft PR fixer, triggers (manual/scheduled/webhook/RQ), API/RBAC, RLS/tenant isolation, UI, notifications, migration, and documentation.

**Overall result: PASS — ready for demo/staging use behind disabled-by-default feature flags.**

---

## 1. Executive Summary

| Area | Result | Evidence |
|---|---|---|
| Backend regression suite | **PASS — 53/53** | `python -m tests.run_all` (includes 3 health-specific suites + RLS catalog/rejection checks) |
| Health scanners & LLM guardrails unit checks | **PASS** | `tests.check_repository_health_scanners` |
| Health end-to-end service/API/integration checks | **PASS** | `tests.check_repository_health` |
| Health QA/security checks | **PASS** | `tests.check_repository_health_qa` |
| UI typecheck | **PASS** | `npm run typecheck` |
| UI production build | **PASS** | `npm run build` (includes `repository-health-page` chunk) |
| Browser UI QA (Playwright/Chromium) | **PASS — 0 console errors** | Temporary workspace + seeded scan/findings; see §5 |
| Migration upgrade/downgrade/re-upgrade | **PASS** | Isolated scratch PostgreSQL database; see §4 |
| RLS on health tables (app role) | **PASS** | `tests.check_repository_health_qa` + `tests.check_rls_enforcement` |
| Local Alembic head | **PASS** | `d8e9f0a1b2c3 (head)` applied locally |

No blocking defects were found in this QA pass. Test-only limitations are documented in §8.

---

## 2. Environment

- OS: Windows (PowerShell), Python 3.14.7 `.venv`, Node.js v24.20.0 / npm 11.19.0.
- Docker Desktop 29.8.0; PostgreSQL 16.15 (`opsflow-postgres`), Redis 7 (`opsflow-redis`).
- Backend tests run with offline AWS settings: `AWS_ENDPOINT_URL=http://127.0.0.1:9`, fake AWS keys, `AWS_EC2_METADATA_DISABLED=true`.
- UI browser QA used Playwright Chromium against local API (`127.0.0.1:8000`) and Vite (`127.0.0.1:5173`) with `HEALTH_AGENT_ENABLED=true`, `HEALTH_LLM_ENABLED=false`, SMTP disabled, and an isolated temporary workspace that was removed afterwards.

---

## 3. Automated Test Results

### 3.1 Backend suite — 53/53 PASS

Command:

```powershell
$env:AWS_ENDPOINT_URL='http://127.0.0.1:9'
$env:AWS_ACCESS_KEY_ID='qa'
$env:AWS_SECRET_ACCESS_KEY='qa'
$env:AWS_DEFAULT_REGION='us-east-1'
$env:AWS_EC2_METADATA_DISABLED='true'
.\.venv\Scripts\python.exe -m tests.run_all
```

Result: `Summary: 53/53 passed`.

Health-specific modules:

- `tests.check_repository_health_scanners` — registry/agents, unused-import detection + deterministic fixer (single/partial/multiline imports, noqa/__init__/future-annotations handling), bug-risk checks, secret detection + masking/placeholders, security rules, dependency rules, test-gap rules, fingerprints, snapshot filters + local git snapshot, LLM strict schema/redaction/evidence validation/retry, notification content.
- `tests.check_repository_health` — scan persistence, masked secret evidence, scan stats/audit, manual Draft PR fixer (analysis-only gate, validation, disposable worktree tests, PR body/CI, dedupe), rescan fingerprint dedupe, auto-resolve of removed findings, opt-in auto-fix Draft PR, CI-failure PR close + audit, scheduler dispatch, API endpoints (agents/status/settings/scans/findings/summary/SARIF/ignore/reopen/feedback/draft-pr), tenant scope, webhook HMAC/invalid/valid/ping.
- `tests.check_repository_health_qa` — new QA regression checks:
  - RLS fail-closed + tenant A/B isolation + cross-tenant update rejection on `health_scans`, `health_findings`, `health_llm_cache` as `opsflow_app_user`.
  - RBAC matrix (viewer/approver read-only; responder scan/ignore/reopen/feedback; admin Draft PR + switch; denied actions return 403).
  - Cross-tenant scan/SARIF/finding-action/summary access returns 404 or empty list.
  - Health env switch off, platform kill switch active, webhook missing secret/invalid JSON/non-push ignored.
  - Atomic scan lock claim, release, and stale lock recovery.
  - LLM cache reuse on second scan with identical commit/file (1 call, cache hit, no duplicate finding).
  - Fixer prerequisites fail closed (`repo_root_missing`, `test_command_missing`) before any GitHub client call.
- `tests.check_rls_enforcement` — updated to verify all 21 forced-RLS tables including the 3 new health tables, policies, ownership, and grants.

### 3.2 UI checks — PASS

- `npm run typecheck` → exit 0.
- `npm run build` → Vite production build succeeded; `repository-health-page` chunk emitted (`18.93 kB` raw / `5.71 kB` gzip in QA build output).

### 3.3 Existing regression coverage

All pre-existing checks (auth/tenancy, credentials, ingestion, webhooks, approval security, sandbox, verification, remediation reliability, LLM guardrails, tracing, weeks 1–6, etc.) remain green in the 53/53 run.

---

## 4. Migration & Database QA

Executed against an isolated scratch database (`opsflow_health_qa_<suffix>`) and dropped afterwards:

| Step | Result |
|---|---|
| `alembic upgrade head` | Reached `d8e9f0a1b2c3` |
| Tables created | `health_scans`, `health_findings`, `health_llm_cache` present |
| RLS catalog | All 3 tables: `relrowsecurity=true`, `relforcerowsecurity=true`, `tenant_isolation` policy references `app.current_tenant_id` on USING and WITH CHECK |
| Grants | `opsflow_app_user` has `SELECT` (and DML) privileges on health tables |
| Project columns | 6 health columns present on `repository_mappings` (`health_scan_enabled`, `health_auto_fix_enabled`, `health_excluded_paths`, `health_severity_threshold`, `health_scan_interval_minutes`, `last_health_scan_at`) |
| Indexes | 15 indexes across health tables including `uq_health_findings_mapping_fingerprint` |
| `alembic downgrade c7d8e9f0a1b2` | Tables, policies, and project columns cleanly removed |
| `alembic upgrade head` again | Migration re-applied successfully (round-trip safe) |
| Local database | `alembic current` → `d8e9f0a1b2c3 (head)` |

**Environment note:** the local Postgres container's `template1` carried a collation-version mismatch for newly created databases; QA created the scratch DB with `TEMPLATE template0`. This is a local Docker/Postgres environment quirk, not an application defect. Existing `opsflow` database and migrations were unaffected.

---

## 5. Browser/UI QA (Playwright)

A temporary workspace (`qahealth-*`) with a project, a completed scan, and three seeded findings (critical secret, medium bug risk, low auto-fixable unused import) was exercised in Chromium:

| Check | Result |
|---|---|
| Login with temporary owner account | PASS |
| `/repository-health` heading + project selector shows project | PASS |
| All 3 findings displayed (secret, bare except, unused import) | PASS |
| Raw AWS key absent from page and detail dialog; `***REDACTED***` shown | PASS |
| Finding detail dialog opens with Accept / Reject / False positive controls | PASS |
| Accept feedback shows toast `Recorded feedback: accepted` | PASS |
| Row **Ignore** updates finding status; **Reopen** restores `open` | PASS |
| Settings → Kill switches shows **Repository health agent** card + badges | PASS |
| Projects → Add project dialog shows health fields (scheduled/webhook scans, auto-fix, exclusions, threshold, interval) | PASS |
| Browser console errors | **0** |

Screenshots captured in ignored `ui/.tmp/health-page.png`, `health-dialog.png`, `health-settings.png`, `health-project-dialog.png`.

## 6. Functional QA Coverage Matrix

| Capability | Verified by | Result |
|---|---|---|
| Multi-agent registry + built-in agents | `check_repository_health_scanners` | PASS |
| Deterministic scanners (AST, secrets, security, dependencies, tests) | `check_repository_health_scanners` | PASS |
| Secret masking in DB/API/UI/LLM prompt; no raw secret leakage | scanner unit + integration + Playwright QA | PASS |
| LLM strict schema, redaction, evidence validation, retries | scanner unit (injected responses) | PASS |
| LLM cache reuse in DB | `check_repository_health_qa` | PASS |
| Snapshot local git + GitHub fallback filters/caps | scanner unit | PASS |
| Scan persistence, stats, audit, dedupe, auto-resolve | `check_repository_health` | PASS |
| Scan lock atomicity + stale recovery | `check_repository_health_qa` | PASS |
| Draft PR fixer + validation + tests + CI pass/dedupe | `check_repository_health` (fake GitHub client) | PASS |
| Auto-fix opt-in gating + cap + analysis-only | `check_repository_health` | PASS |
| CI failure closes Draft PR + audit | `check_repository_health` | PASS |
| Fixer prerequisites fail closed | `check_repository_health_qa` | PASS |
| API endpoints, filters, SARIF, feedback/ignore/reopen | `check_repository_health` + QA | PASS |
| RBAC role matrix | `check_repository_health_qa` | PASS |
| Tenant isolation + RLS fail-closed | `check_repository_health_qa` + `check_rls_enforcement` | PASS |
| Health/platform kill switches + webhook edge cases | `check_repository_health_qa` | PASS |
| Scheduler due-project dispatch | `check_repository_health` (mocked scan execution) | PASS |
| Webhook HMAC + push dispatch | `check_repository_health` + QA | PASS |
| Optional notification email body | `check_repository_health_scanners` (mocked SMTP) | PASS |
| Migration upgrade/downgrade/re-upgrade | Scratch DB QA | PASS |
| UI typecheck/build + browser flows | UI commands + Playwright QA | PASS |

---

## 7. Findings & Defects

### 7.1 Product defects found and fixed before QA sign-off

- **Diff patch trailing-blank-context bug (Windows/`git apply`)**: `unified_diff.rstrip()` stripped the space/newline of a trailing blank context line, producing `corrupt patch` for diffs ending in context blank lines. Fixed in `app/agents/health/fixer.py`, `app/code_fix/validation.py`, and `app/code_fix/test_runner.py` by normalizing only newline endings (`rstrip("\n") + "\n"`, `newline="\n"`).
- **Ruff optionality**: validation previously assumed `.venv` had Ruff installed. Fixed `_find_ruff` in `app/agents/health/fixer.py` and `app/code_fix/validation.py` to probe availability and skip cleanly when Ruff is absent.

### 7.2 Defects found in this QA pass

- None blocking in application code. All new QA checks passed on first run after test-fixture adjustments.

### 7.3 Observations / non-blocking caveats

1. **Live Ollama path not exercised end-to-end**: LLM review was verified with injected/mocked model responses (strict schema, redaction, evidence filtering, retries, cache). A live `HEALTH_LLM_ENABLED=true` scan against Ollama was not run during QA.
2. **Real GitHub network operations not exercised**: snapshot/fixer/PR/CI paths were tested with local git + a fake GitHub client to avoid creating real Draft PRs or touching live repositories. GitHub API client methods (`get_tree`, `get_blob`, `create_tree_multi`, `find_open_pull_request`, `update_pr_state`) should be smoke-tested with a staging repo/installation before production enablement.
3. **Live RQ worker process**: queueing was tested with mocked enqueue and CLI/inline scan execution; a long-running `python -m worker.main --queue health` process was not kept running during QA.
4. **Live GitHub webhook delivery**: HMAC verification and push dispatch verified via HTTP tests; actual GitHub webhook delivery not exercised.
5. **RLS runtime role caveat (pre-existing)**: local API/tests still connect as owner `opsflow` (superuser); RLS behavior was explicitly verified as `opsflow_app_user` in QA. Production must use the non-owner app role.
6. **Scheduler interval semantics**: scheduled scans run when the interval has elapsed and no active scan exists; unchanged branch SHA is not skipped (a scan still refreshes findings and resolves removed ones).
7. **Future extensions**: grouped multi-finding PRs, external scanner adapters (Ruff/Bandit/Semgrep), containerized scanner execution, GitHub Checks annotations, and live LLM tuning remain future work and are documented in the user guide.

---

## 8. Documentation Delivered

- **User guide:** [docs/15-repository-health-user-guide.md](./docs/15-repository-health-user-guide.md) — prerequisites, enabling, project settings, roles, UI walkthrough, API/CLI examples, triggers, findings/actions, Draft PR workflow, configuration reference, troubleshooting, limitations.
- **Technical reference:** [docs/14-repository-health.md](./docs/14-repository-health.md) — architecture, modules, data model, API, observability.
- **Updated:** `docs/README.md`, `docs/02-architecture.md`, `.env.example`, `QA_REPORT.md`.
- **QA report:** this document.

---

## 9. Recommendation

**PASS — approve for demo/staging use.**
Keep `HEALTH_AGENT_ENABLED=false` (default) until an operator enables it; enable per workspace/project deliberately, configure project `local_repo_root` + `test_command` before enabling auto-fix/PRs, and perform a staging run against a non-production GitHub repository before production rollout.
