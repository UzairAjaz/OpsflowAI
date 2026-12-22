# Repository Health Agent — How to Use It

This guide explains how to enable, configure, run, and use OpsFlow's proactive **Repository Health Agent** from the UI, API, scheduler, and GitHub webhooks. For architecture, internals, and module details see [14 — Repository Health](./14-repository-health.md). For QA evidence see [Repository Health QA Report](../REPOSITORY_HEALTH_QA_REPORT.md).

---

## 1. What it does

The health agent scans a connected GitHub repository before production errors happen and stores findings per project:

| Area | Built-in agent | Examples |
|---|---|---|
| Secrets | `repository_health` | Hardcoded AWS keys, GitHub/Slack/Stripe/Google tokens, private key headers, JWTs, credential assignments. **Always masked and report-only.** |
| Code quality / bugs | `repository_health` | Unused Python imports (auto-fixable), bare `except:`, swallowed exceptions, mutable default arguments. |
| Security | `security_review` | `eval`/`exec`, `os.system`, `subprocess(..., shell=True)`, unsafe `yaml.load`, `verify=False`, weak hashes, unsafe `pickle`, debug mode, SQL string interpolation. |
| Dependencies | `dependency_audit` | Unpinned Python requirements, `--trusted-host`, plaintext HTTP indexes/URLs, wildcard JS dependencies, unpinned Docker base images. |
| Tests | `test_gap` | Python modules not referenced by tests (heuristic), skipped/xfail tests. |
| Semantic review | `repository_health` + Ollama (optional) | Bounded advisory review of selected files for logic bugs, security nuances, and tech debt. |

**Safety model**

- Scans and findings are **report-only by default**.
- Automatic Draft PR creation is **off by default** and only works for allowlisted deterministic fixes (currently unused imports) after validation and project tests pass.
- Secret values are **never** stored, returned, or displayed raw; findings contain masked excerpts only.
- Human review is always required. Draft PRs are never auto-merged.
- LLM findings are advisory (`auto-fixable = false`).

---

## 2. Prerequisites

1. Apply the database migration (adds health tables, RLS, and project health columns):

   ```powershell
   .\.venv\Scripts\python.exe -m alembic upgrade head
   ```

   Expected head: `d8e9f0a1b2c3`.

2. Start Postgres and Redis (for example `docker start opsflow-postgres opsflow-redis`).

3. Configure environment variables in `.env`:

   ```env
   # Master switch (required; default false)
   HEALTH_AGENT_ENABLED=true

   # Optional semantic LLM review (requires Ollama)
   HEALTH_LLM_ENABLED=false
   OLLAMA_BASE_URL=http://localhost:11434
   OLLAMA_CODE_MODEL=qwen2.5-coder:3b

   # Optional tuning
   HEALTH_MAX_FILES=500
   HEALTH_MAX_FILE_BYTES=200000
   HEALTH_MAX_PRS_PER_SCAN=3
   HEALTH_REQUIRED_CHECKS=test,lint
   HEALTH_CI_TIMEOUT_SECONDS=120
   HEALTH_SCAN_INTERVAL_MINUTES=1440

   # Optional triggers / notifications
   HEALTH_WEBHOOK_SECRET=
   HEALTH_NOTIFICATIONS_ENABLED=false
   ```

   > The platform-wide code-fix kill switch (`CODE_FIX_ENABLED` / `code_fix.global_enabled`) pauses health automation too. Keep it enabled while using health scans.

4. Start the API and UI:

   ```powershell
   .\.venv\Scripts\python.exe -m uvicorn api.main:app --host 127.0.0.1 --port 8000
   cd ui; npm run dev
   ```

5. Start workers depending on how you trigger scans:

   ```powershell
   # Processes scans queued by the UI/API/scheduler/webhook (dedicated health queue)
   .\.venv\Scripts\python.exe -m worker.main --queue health

   # Optional: schedules due project scans every HEALTH_SCHEDULER_POLL_SECONDS
   .\.venv\Scripts\python.exe -m app.agents.health.worker
   ```

   Without the health RQ worker, manually queued scans stay in `queued` status.

---

## 3. Enable in the UI

### 3.1 Workspace health switch

1. Sign in and open **Settings → Kill switches**.
2. Find the **Repository health agent** card.
3. Confirm badges:
   - `environment on` — `HEALTH_AGENT_ENABLED=true`
   - `workspace on` — toggle in this card is enabled
   - `effective on` — env + workspace + platform switches all allow scans
   - `llm on/off` — whether `HEALTH_LLM_ENABLED` is enabled
4. Use the switch to pause or resume health automation for the workspace without changing reactive code-fix switches.

### 3.2 Project configuration

1. Open **Projects** and edit an existing project (or add one).
2. In the **Repository Health Agent** section configure:
   - **Scheduled & webhook scans** — enables the scheduler and GitHub push webhook for this project.
   - **Auto-fix Draft PRs** — allows allowlisted deterministic fixes to open Draft PRs automatically after scans (bounded by `HEALTH_MAX_PRS_PER_SCAN`).
   - **Excluded paths** — comma/newline-separated prefixes or globs skipped during scans (for example `vendor/, tests/fixtures/, *.generated.py`).
   - **Minimum severity to store** — `low` (default), `medium`, `high`, or `critical`.
   - **Scan interval (minutes)** — used by the scheduler (default `1440` = daily).
3. Ensure **Test command** and **Local repository path** are configured on the project:
   - They are **required** before OpsFlow will open a health Draft PR (fail-closed safety).
   - The local path is also the preferred fast snapshot source; without it, snapshots use the GitHub tree/blob API.
4. Save the project.

### 3.3 Roles and permissions

| Action | Viewer | Approver | Responder | Admin / Owner |
|---|---|---|---|---|
| View health page, summary, scans, findings, SARIF | Yes | Yes | Yes | Yes |
| Trigger a scan | No | No | Yes | Yes |
| Ignore / reopen a finding | No | No | Yes | Yes |
| Submit finding feedback | No | No | Yes | Yes |
| Open a Draft PR manually | No | No | No | Yes |
| Change the workspace health switch | No | No | No | Yes |

---

## 4. Run and review scans

### 4.1 From the UI

1. Click **Repository health** in the sidebar.
2. Choose a project (or **All projects** for a tenant-wide rollup).
3. Optional filters: **Severity**, **Status**, **Category**, and **Search**.
4. Optional: toggle **Include LLM review** (only available when `HEALTH_LLM_ENABLED=true`).
5. Click **Run scan**.
   - If the project already has a queued/running scan, OpsFlow returns that active scan instead of creating a duplicate.
   - While a scan is queued/running, the page refreshes automatically.
6. Review **Scan history** at the bottom for status, trigger (`manual`, `scheduled`, `webhook`), branch/commit, finding counts, duration, and errors.

### 4.2 From the API / CLI

Queue a manual scan (replace values with your workspace/project IDs and bearer token):

```bash
curl -X POST http://127.0.0.1:8000/api/v1/repository-health/scans \
  -H "Authorization: Bearer $OPSFLOW_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "mapping_id": "<project-uuid>",
    "agents": ["repository_health", "security_review", "dependency_audit", "test_gap"],
    "use_llm": false
  }'
```

List findings or inspect status/summary:

```bash
curl "http://127.0.0.1:8000/api/v1/repository-health/findings?mapping_id=<project-uuid>&status=open&severity=high" \
  -H "Authorization: Bearer $OPSFLOW_TOKEN"

curl "http://127.0.0.1:8000/api/v1/repository-health/status?mapping_id=<project-uuid>" \
  -H "Authorization: Bearer $OPSFLOW_TOKEN"

curl "http://127.0.0.1:8000/api/v1/repository-health/summary" \
  -H "Authorization: Bearer $OPSFLOW_TOKEN"
```

Local CLI options:

```powershell
# Create and run all due scheduled scans inline (no RQ worker needed)
.\.venv\Scripts\python.exe -m app.agents.health.worker --once --inline

# Run one existing scan inline
.\.venv\Scripts\python.exe -m app.agents.health.worker --scan-id <scan-uuid> --tenant-id <tenant-id>

# Run the health RQ worker
.\.venv\Scripts\python.exe -m app.agents.health.worker --rq --burst
```

### 4.3 Scheduled scans

- Enable **Scheduled & webhook scans** on the project and set **Scan interval (minutes)**.
- Run the scheduler worker (`python -m app.agents.health.worker`).
- A project becomes due when `last_health_scan_at` is empty or older than the interval. Active scans are skipped to avoid duplicates.
- Scheduled scans use the LLM review when `HEALTH_LLM_ENABLED=true`.

### 4.4 GitHub push webhook (optional)

1. Set `HEALTH_WEBHOOK_SECRET` in `.env` and restart the API.
2. In GitHub: repository **Settings → Webhooks → Add webhook**:
   - Payload URL: `https://<your-opsflow-api>/api/v1/webhooks/github`
   - Content type: `application/json`
   - Secret: same value as `HEALTH_WEBHOOK_SECRET`
   - Events: **Just the push event**
3. A push queues a scan for projects where:
   - `repo_full_name` matches the repository,
   - the pushed branch matches the project `target_branch`,
   - project `enabled` and `health_scan_enabled` are true,
   - the health agent is enabled and not paused.
4. Requests are verified with `X-Hub-Signature-256`; missing secret returns `503`, invalid signature returns `401`.

---

## 5. Understand findings and take action

### 5.1 Finding details

Click a finding row to open the detail dialog. It shows:

- **Severity / status / category / source** (`deterministic` or `LLM review`).
- **File and line** plus rule ID and agent name.
- **Explanation** and **suggested fix**.
- **Evidence (secrets masked)** — secret values are replaced with `***REDACTED***`.
- **Draft PR link / CI status** if a Draft PR exists, or the fix error if one failed.

### 5.2 Actions

- **Accept / Reject / False positive** — records feedback on the finding and writes an audit event. **False positive** also marks the finding ignored. Feedback is intended to guide future triage/learning.
- **Ignore** — hides a finding from active work; ignored findings stay ignored across rescans and are not auto-resolved.
- **Reopen** — moves an ignored or resolved finding back to `open`.
- **Draft PR** — available to admins for `auto-fixable` open findings (currently unused imports). Runs validation, project tests, and opens a Draft PR against the project target branch.

### 5.3 Finding lifecycle

```
open ──► pr_opened ──► resolved (finding disappears on a clean rescan)
  │            │
  ├──► ignored └──► ci_failed (Draft PR closed automatically)
  └──► resolved ──► open (finding returns on a later scan)
```

- Findings are deduplicated per project by a stable fingerprint (path + rule + masked evidence), so moving code up/down does not create duplicates.
- A finding is auto-resolved only after a **clean scan** (all selected agents completed without errors).
- Removed secrets are marked resolved on the next clean scan, but **rotate any leaked credential yourself**.

### 5.4 Export SARIF

Export a scan's findings for GitHub code scanning or other SARIF consumers:

```bash
curl "http://127.0.0.1:8000/api/v1/repository-health/scans/<scan-uuid>/sarif" \
  -H "Authorization: Bearer $OPSFLOW_TOKEN" \
  -o health.sarif
```

---

## 6. Draft PR workflow

A Draft PR is created only when **all** of these are true:

- The finding is open and `auto_fixable` (currently `unused_import` only).
- The rule is in the deterministic allowlist.
- The health agent is enabled and the platform kill switch is not paused.
- `CODE_FIX_ANALYSIS_ONLY` / tenant `code_fix.analysis_only` is off.
- The project has a valid `local_repo_root` directory and a non-empty `test_command`.
- For automatic PRs after a scan: project **Auto-fix Draft PRs** is enabled.
- Manual PRs require the **admin/owner** role.

What happens:

1. Fetch the file at the project target branch head.
2. Apply the deterministic fix and build a unified diff.
3. Validate path policy (`GITHUB_DENIED_PATHS`), diff size (`GITHUB_MAX_DIFF_LINES`), secret scan of added lines, `git apply --check`, Python compile, and Ruff when available.
4. Run the project's `test_command` in a disposable git worktree; tests must pass.
5. Create a branch `opsflow/health-<fingerprint-prefix>`, commit, and open a Draft PR against the project `target_branch`.
6. Poll required checks (`HEALTH_REQUIRED_CHECKS`, timeout `HEALTH_CI_TIMEOUT_SECONDS`) and update the PR body.
7. If CI fails, close the Draft PR and record `ci_failed` (no merge/revert needed since it was never merged).
8. Automatic PRs are capped per scan by `HEALTH_MAX_PRS_PER_SCAN`; one Draft PR is opened per finding and existing open PRs are reused/linked instead of duplicated.

Human review is always required before merging.

---

## 7. Configuration reference

### Environment variables

| Variable | Default | Purpose |
|---|---|---|
| `HEALTH_AGENT_ENABLED` | `false` | Environment master switch for health agent. |
| `HEALTH_QUEUE_NAME` | `health` | Dedicated RQ queue for scans. |
| `HEALTH_SCHEDULER_POLL_SECONDS` | `60` | Scheduler polling interval. |
| `HEALTH_SCAN_INTERVAL_MINUTES` | `1440` | Default project scan interval fallback. |
| `HEALTH_MAX_FILES` | `500` | Max files included in a snapshot. |
| `HEALTH_MAX_FILE_BYTES` | `200000` | Max size per file. |
| `HEALTH_MAX_PRS_PER_SCAN` | `3` | Max auto Draft PRs per scan. |
| `HEALTH_REQUIRED_CHECKS` | `test,lint` | Comma-separated CI check names to wait for. |
| `HEALTH_CI_TIMEOUT_SECONDS` | `120` | CI check wait timeout (0 skips waiting). |
| `HEALTH_SCAN_LOCK_STALE_SECONDS` | `1800` | Stale scan lock recovery window. |
| `HEALTH_LLM_ENABLED` | `false` | Enables optional Ollama review. |
| `HEALTH_LLM_MAX_FILES` | `12` | Max files reviewed by LLM per scan. |
| `HEALTH_LLM_MAX_FILE_CHARS` | `60000` | Max characters per file for LLM review. |
| `HEALTH_LLM_MAX_SECONDS` | `300` | Per-scan LLM time budget (0 = unlimited). |
| `HEALTH_WEBHOOK_SECRET` | empty | HMAC secret for `/api/v1/webhooks/github`; empty disables webhook (503). |
| `HEALTH_NOTIFICATIONS_ENABLED` | `false` | Optional Gmail notifications for health Draft PR/CI failure. |

### System/tenant settings

| Key | Scope | Default | Purpose |
|---|---|---|---|
| `health_agent.global_enabled` | platform (`system_settings`) | `true` | Platform health switch. |
| `health_agent.enabled` | tenant (`tenant_settings`) | `true` | Workspace health switch controlled from Settings. |

Platform-wide `code_fix.global_enabled` / `CODE_FIX_ENABLED` also pauses health automation.

### Project fields

| Field | Default | Meaning |
|---|---|---|
| `health_scan_enabled` | `false` | Allow scheduled and webhook scans. |
| `health_auto_fix_enabled` | `false` | Auto-open Draft PRs for allowlisted deterministic fixes. |
| `health_excluded_paths` | empty | Comma/newline-separated paths/globs to skip. |
| `health_severity_threshold` | `low` | Minimum severity stored (`low`/`medium`/`high`/`critical`). |
| `health_scan_interval_minutes` | `1440` | Scheduler interval per project. |

### API endpoints (`/api/v1/repository-health`)

| Method | Path | Roles | Purpose |
|---|---|---|---|
| GET | `/agents` | reader | List registered agents. |
| GET | `/status?mapping_id=` | reader | Effective switches and LLM availability. |
| PUT | `/settings` | admin | Toggle workspace/platform health switch. |
| GET | `/summary?mapping_id=` | reader | Tenant (or platform-admin all) rollup + per-project summary. |
| GET | `/scans?mapping_id=&status=` | reader | Recent scan history. |
| POST | `/scans` | responder/admin | Queue a scan (dedupes active scan for project). |
| GET | `/scans/{id}` | reader | Scan detail and findings from that scan. |
| GET | `/scans/{id}/sarif` | reader | SARIF 2.1.0 export. |
| GET | `/findings` | reader | Filter findings by mapping/status/severity/category/agent/search. |
| POST | `/findings/{id}/ignore` | responder/admin | Ignore with optional reason. |
| POST | `/findings/{id}/reopen` | responder/admin | Reopen ignored/resolved finding. |
| POST | `/findings/{id}/feedback` | responder/admin | `accepted` / `rejected` / `false_positive`. |
| POST | `/findings/{id}/draft-pr` | admin | Manual Draft PR for auto-fixable finding. |
| POST | `/api/v1/webhooks/github` | HMAC | GitHub push webhook trigger. |

---

## 8. Troubleshooting

| Symptom | Likely cause / fix |
|---|---|
| **Run scan** disabled or `409 repository health agent is disabled/paused` | `HEALTH_AGENT_ENABLED=false`; workspace switch off in Settings; project disabled; platform kill switch (`CODE_FIX_ENABLED` / `code_fix.global_enabled`) paused; or health platform kill switch off. Check **Status** endpoint or the Settings banner. |
| Scan stays `queued` | Health RQ worker is not running. Start `python -m worker.main --queue health` and confirm Redis is reachable. |
| Scan fails with snapshot error | Branch not found, GitHub App credentials/installation invalid, or local repo cannot fetch the commit. Check scan `error`, audit `health.scan_failed`, and project `target_branch`/`github_installation_id`/`local_repo_root`. |
| No **Draft PR** button | Finding is not auto-fixable (only deterministic unused imports are), you are not admin/owner, or auto-fix is off. Also check `local_repo_root` + `test_command` are configured on the project. |
| Draft PR failed with `repo_root_missing` / `test_command_missing` | Configure both project fields, then retry the Draft PR action. |
| Draft PR tests fail or CI fails | Fixes fail closed. `fix_error` / PR body shows test/CI details; CI-failed Draft PRs are closed automatically and the finding records `ci_failed`. |
| LLM review toggle disabled | Set `HEALTH_LLM_ENABLED=true`, restart the API, and ensure Ollama is running with `OLLAMA_CODE_MODEL` available. Deterministic scans still work without LLM. |
| Webhook returns `503` / `401` | `HEALTH_WEBHOOK_SECRET` is empty or signature does not match. Configure the same secret in GitHub and restart the API. |
| Webhook accepted but no scan queued | Repository name/branch does not match a project with `health_scan_enabled=true`, health agent disabled, platform paused, or an active scan already exists (deduplicated). |
| Scheduled scans not running | Scheduler worker (`python -m app.agents.health.worker`) is not running, project `health_scan_enabled=false`, interval not elapsed, or an active scan exists. |
| Finding shows `ignored` and rescans don't reopen it | Expected: ignored findings stay sticky. Use **Reopen** or submit `false_positive` feedback deliberately. |

---

## 9. Current limitations

- Python is the primary language for deterministic AST/quality/test-gap checks; requirements, `package.json`, and Dockerfiles are also inspected. Other languages are extension points.
- Automatic fixes are intentionally limited to unused imports. Secrets and security findings are **report-only**.
- Draft PRs require a local repository path and project test command for safety.
- One Draft PR per finding (grouped multi-finding PRs are not implemented).
- External scanner adapters (Ruff/Bandit/Semgrep), containerized scanner execution, and GitHub Checks annotations are future extension points. Deterministic checks use Python's standard library.
- Actions/branch protection or auto-merge are intentionally **not** performed.
