# 14 — Repository Health Agent

> **How to use it:** see the step-by-step [Repository Health User Guide](./15-repository-health-user-guide.md).  
> **QA evidence:** see the [Repository Health QA Report](../REPOSITORY_HEALTH_QA_REPORT.md).

OpsFlow's proactive **Repository Health Agent** scans connected GitHub repositories before production errors happen. It combines deterministic static scanners with bounded, optional Ollama review, stores deduplicated findings per project, and can open Draft PRs for allowlisted deterministic fixes for human review.

## Multi-agent platform

The feature lives under `app/agents/` and is the first implementation of the shared multi-agent runtime:

- `app/agents/runtime/contracts.py` — shared `FindingDraft`, `SourceFile`, `RepoSnapshot`, `AgentContext`, `AgentResult`, `AgentSpec` contracts.
- `app/agents/runtime/registry.py` — agent registry (`get_registry()`, `resolve_agent_names()`); agents are selected per scan.
- `app/agents/runtime/snapshot.py` — bounded repository snapshot builder (local git preferred, GitHub tree/blob fallback, path/size exclusions).
- `app/agents/runtime/fingerprints.py` — stable finding fingerprints and evidence sanitization.
- `app/agents/runtime/kill_switch.py` — platform/tenant/project health feature gates.
- `app/agents/runtime/locks.py` — atomic per-scan claim/release with stale lock recovery.

Built-in agents:

| Agent | Checks |
|---|---|
| `repository_health` | Unused Python imports (auto-fixable), bare `except`, swallowed exceptions, mutable defaults, hardcoded secrets (masked), optional Ollama semantic review |
| `security_review` | `eval`/`exec`, `os.system`, `subprocess(..., shell=True)`, unsafe `yaml.load`, `verify=False`, weak hashes, unsafe pickle, debug mode, SQL string interpolation |
| `dependency_audit` | Unpinned Python requirements, `--trusted-host`, plaintext HTTP indexes/URLs, wildcard JS dependencies, unpinned Docker base images |
| `test_gap` | Python modules not referenced by tests (heuristic), skipped/xfail tests |

## Scanning strategy

- **Deterministic first:** stdlib `ast`, token/regex scanners, JSON parsing — fast, zero cost, reproducible in CI.
- **Secrets are report-only:** raw secret values are never stored, logged, returned by the API, sent to the LLM, or written to PR bodies. Findings store only masked excerpts.
- **LLM review (optional):** gated by `HEALTH_LLM_ENABLED` and per-scan `use_llm`. Content is redacted before sending to Ollama, file count/size/time are bounded, output uses strict Pydantic V2 schemas via `app/llm_guardrails.py`, and evidence must appear verbatim in the file. Results are cached by `(model, prompt_version, path, blob_sha)` in `health_llm_cache`. LLM findings are advisory (`auto_fixable=false`).
- **Snapshot:** local git object reads when `local_repo_root` exists; otherwise GitHub recursive tree + blob API. Skips vendor/build/binary/lock files, respects `repo_path`, `health_excluded_paths`, and size/file caps (`HEALTH_MAX_FILES`, `HEALTH_MAX_FILE_BYTES`).
- **Dedupe/lifecycle:** findings upsert by `(mapping_id, fingerprint)`; line moves keep the same fingerprint. Missing findings auto-resolve only after a clean scan (no agent failures); ignored findings stay sticky.

## Feature gates

Health automation is separate from reactive code-fix flags:

1. Environment master: `HEALTH_AGENT_ENABLED` (default `false`).
2. Platform kill switch: existing platform `code_fix.global_enabled` / `CODE_FIX_ENABLED` pause (platform-wide automation), plus health platform setting `health_agent.global_enabled` (default `true`; tenant override `health_agent.enabled` in `tenant_settings`).
3. Project settings (`repository_mappings`): `health_scan_enabled` (scheduled/webhook scans), `health_auto_fix_enabled` (automatic Draft PRs after scans), `health_excluded_paths`, `health_severity_threshold`, `health_scan_interval_minutes`.
4. `CODE_FIX_ANALYSIS_ONLY` / tenant `code_fix.analysis_only` forces report-only scans; Draft PR creation is blocked.

Manual scans require the environment/global/project switches and a non-viewer role (`responder`/`admin`); Draft PR creation requires `admin`.

## Triggers

- **Manual:** UI **Repository health** page or `POST /api/v1/repository-health/scans` (queued on the dedicated RQ `health` queue).
- **Scheduled:** `python -m app.agents.health.worker` polls due projects every `HEALTH_SCHEDULER_POLL_SECONDS`; `--once [--inline]` runs a single pass; `--scan-id <uuid>` runs one scan inline.
- **GitHub push webhook (optional):** `POST /api/v1/webhooks/github` with `X-Hub-Signature-256` verified against `HEALTH_WEBHOOK_SECRET`. Push events to a project's `target_branch` queue a `webhook` scan when the project has `health_scan_enabled`.
- **RQ worker:** `python -m worker.main --queue health` (or `python -m app.agents.health.worker --rq`) processes the `health` queue separately from `incidents`.

## Draft PR creation

Only allowlisted deterministic fixes create Draft PRs; currently `unused_import`.

Requirements (fail closed):

- `auto_fixable=true`, finding rule in allowlist, finding not ignored/resolved.
- `local_repo_root` directory and `test_command` configured.
- Analysis-only and kill switches off.
- For automatic PRs during scans: `health_auto_fix_enabled`; manual per-finding PR requires admin and `manual=True`.

Flow: fetch file at branch head → apply deterministic fix → validation (denied paths, diff limits, added-line secret scan, `git apply --check`, `py_compile`, Ruff when available) → disposable-worktree project tests must pass → create blob/tree/commit/branch `opsflow/health-<fingerprint[:10]>` → open Draft PR against `target_branch` (deduped against existing open PR) → poll required checks (`HEALTH_REQUIRED_CHECKS`, timeout `HEALTH_CI_TIMEOUT_SECONDS`) → update PR body; CI failure closes the Draft PR and records `ci_failed`. Auto PRs are capped by `HEALTH_MAX_PRS_PER_SCAN`. Optional Gmail notifications for health Draft PRs and CI failures are gated by `HEALTH_NOTIFICATIONS_ENABLED` (default `false`).

## API overview (`/api/v1/repository-health`)

| Method | Path | Notes |
|---|---|---|
| GET | `/agents` | Registered agents and metadata |
| GET | `/status?mapping_id=` | Effective feature gates / kill switches |
| PUT | `/settings` | Admin toggle for platform/tenant health switch (`health_agent.*`) |
| GET | `/summary?mapping_id=` | Tenant-scoped (or platform-admin all) rollup + per-project summary |
| GET | `/scans?mapping_id=&status=` | Scan history |
| POST | `/scans` | Queue a scan (responder/admin; dedupes active scan for project) |
| GET | `/scans/{id}` | Scan detail with findings from that scan |
| GET | `/scans/{id}/sarif` | SARIF 2.1.0 export |
| GET | `/findings` | Filter by mapping/status/severity/category/agent/search |
| POST | `/findings/{id}/ignore` | Ignore with optional reason (audited) |
| POST | `/findings/{id}/reopen` | Reopen ignored/resolved finding |
| POST | `/findings/{id}/feedback` | `accepted` / `rejected` / `false_positive` feedback loop |
| POST | `/findings/{id}/draft-pr` | Admin-only manual Draft PR for auto-fixable finding |

Audit actions: `health.scan_requested`, `health.scan_completed`, `health.scan_failed`, `health.finding_ignored`, `health.finding_reopened`, `health.finding_feedback`, `health.pr_opened`, `health.pr_exists`, `health.pr_closed_ci_failed`, `health.patch_invalid`, `health.tests_failed`, `health.fix_skipped`, `health.fix_failed`, `health.ci_*`.

## Data model & RLS

Migration `d8e9f0a1b2c3` adds:

- `health_scans` — queued/running/completed/failed runs, base commit, stats, processing lock.
- `health_findings` — canonical deduped findings per project with status, masked evidence, PR/CI state, feedback.
- `health_llm_cache` — per-tenant content-hash LLM review cache.
- Project columns listed above.

All three tables have forced RLS with the shared `tenant_isolation` policy. Workers check the platform kill switch before loading tenant data and set tenant context before DB work.

## Observability

OTel spans: `health.scan`, `health.snapshot`, `health.agent.<name>`, `health.llm.review`, `health.llm.request`, `health.fix`, `github.fetch_context`, `patch.validate`, `project.tests`, `github.pr_open`, `github.ci_wait`, `rq.health_scan`, `webhook.github_push`. RQ jobs carry W3C trace context via `rq_trace_kwargs`.

## Local run

```powershell
# Enable feature in .env
HEALTH_AGENT_ENABLED=true

# Run one scan inline for a project (or use the UI / API)
python -m app.agents.health.worker --once --inline

# Or run the scheduled scanner + health RQ worker
python -m app.agents.health.worker
python -m worker.main --queue health
```
