# OpsFlow UI API (Step 1)

All routes are prefixed with `/api/v1` and use the existing `get_principal` auth
(`Authorization: Bearer`, `X-API-Key`, or `AUTH_DEV_MODE`). Tenant scope and
roles are enforced server-side.

## Incidents

| Method | Path | Purpose |
|---|---|---|
| GET | `/incidents` | Filtered, cursor-paginated incident list |
| GET | `/incidents/{thread_id}` | Full incident detail |
| GET | `/incidents/{thread_id}/timeline` | Audit/timestamp timeline |
| GET | `/incidents/{thread_id}/patch` | Patch, validation, PR fields |
| GET | `/incidents/{thread_id}/verification` | Merge/verification/revert fields |
| POST | `/incidents/{thread_id}/acknowledge` | Audit-only acknowledgement |
| POST | `/incidents/{thread_id}/retry-fix` | Queue a code-fix retry |
| POST | `/incidents/{thread_id}/verify` | Run post-merge verification |
| POST | `/incidents/{thread_id}/revert` | Open a Draft revert PR |

List filters: `tenant_id`, `service`, `status` (repeatable), `severity`
(repeatable), `environment`, `q`, `created_after`, `created_before`,
`pr_state`, `limit`, `cursor`.

Incident `stage` is derived:

`ingested -> analyzed -> patch -> pr -> merged -> verified`

`rejected` and `analysis_only` are surfaced via `status` and `stage`.

## Dashboard

| Method | Path | Purpose |
|---|---|---|
| GET | `/dashboard/summary` | Open/resolved/regressed/approval/DLQ counts |
| GET | `/dashboard/trend?days=7` | Daily buckets stacked by status |

## Health

| Method | Path | Purpose |
|---|---|---|
| GET | `/health/integrations` | Postgres, Redis, SQS, Ollama status |

Health checks are real, cached for 15 seconds, and run in parallel. A missing
AWS credential or unavailable service returns `unknown`/`down`, not a 500.

## Projects and settings

| Method | Path | Purpose |
|---|---|---|
| GET | `/projects` | List project profiles |
| POST | `/projects` | Create a profile; creates its tenant if missing |
| PUT | `/projects/{mapping_id}` | Update a profile |
| DELETE | `/projects/{mapping_id}` | Delete a profile |
| PUT | `/projects/{mapping_id}/kill-switch` | Pause code fixes for one project |
| GET | `/settings/kill-switch` | Global + per-project effective state |
| PUT | `/settings/kill-switch` | Toggle the persistent global switch |

Effective code fix =

`CODE_FIX_ENABLED` (environment master)
AND `system_settings.code_fix.global_enabled`
AND `repository_mappings.enabled`
AND `repository_mappings.code_fix_enabled`

The global switch is stored in `system_settings`; per-project state is stored on
the project profile. The environment master switch cannot be overridden from the
UI.

## Approvals

| Method | Path | Purpose |
|---|---|---|
| GET | `/approvals/pending` | Remediation approvals and Draft PR reviews |
| POST | `/approvals/{thread_id}` | Existing remediation approve/reject action |

Approval queue rows carry `approval_type`: `remediation` or `draft_pr`.
Draft PR reviews link to GitHub; the UI never merges.

## Auth

| Method | Path | Purpose |
|---|---|---|
| GET | `/auth/me` | Current principal and role |

Roles: `viewer`, `responder`, `approver`, `admin`. A platform admin principal
uses `tenant_id="*"` to see all tenants.

## Test command execution

`repository_mappings.test_command` is executed in a disposable git worktree at
the incident commit. The patch is applied first. Results are stored in
`incidents.validation_result`:

```json
{
  "static": {"ok": true, "errors": [], "added_lines": 1, "removed_lines": 1},
  "tests": {
    "status": "passed",
    "command": "python -m pytest tests/test_usage.py",
    "exit_code": 0,
    "duration_ms": 1023,
    "output": "..."
  }
}
```

A failed or timed-out test command blocks Draft PR creation and sets
`fix_status="tests_failed"`.

## Running locally

```powershell
.\.venv\Scripts\python.exe -m uvicorn api.main:app --port 8000
```

For UI-triggered `retry-fix` jobs, run the RQ worker:

```powershell
.\.venv\Scripts\python.exe -m worker.main
```

No seed data is required. The first project created through `POST /projects`
also creates its tenant.
