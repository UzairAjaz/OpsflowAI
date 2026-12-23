# 16 — Institutional Memory & Self-Improving Remediation

OpsFlow's **Institutional Memory** turns every incident, fix, verification outcome, revert, health finding, review decision, and postmortem into tenant-scoped memory. Similar historical records are retrieved and, when prompt injection is enabled, injected as cited context into reactive patch generation and proactive health review. Every workspace keeps its own memory; nothing is shared across tenants.

---

## 1. Capabilities

- **Outcome-aware ingestion** with secret redaction, idempotent upsert, embeddings, and audit trail.
- **Tenant-scoped retrieval** combining pgvector cosine similarity with lexical/metadata matching, outcome-score weighting, recency decay, project/service boosts, and strict char budgets.
- **Shadow mode** (default): retrieval runs and citations are recorded in `memory_retrievals`, but nothing is injected into LLM prompts yet.
- **Prompt injection mode**: bounded `<reference_memory>` block is added to:
  - `app/code_fix/llm.py` reactive patch generation.
  - `app/agents/health/llm.py` proactive LLM review (prompt version bumped to `health-llm-v2`; memory context hash included in `health_llm_cache` key).
- **Citation/explainability trail**: incident UI shows similar memories, retrieval history (shadow vs injected), and which memories were cited.
- **Postmortem drafts**: structured LLM-assisted postmortem (strict Pydantic V2 schema via `llm_guardrails`) with deterministic template fallback; stored as memory linked to the incident.
- **Feedback/outcome learning**: merge/verify/revert/resurface outcomes and health `accepted`/`rejected`/`false_positive` feedback update `outcome_score`, which influences future ranking (no automatic guardrail/threshold changes).
- **Backfill CLI** for existing incidents, fixes, health findings, and `FixOutcome` rows.

Memory is advisory. Human review remains mandatory; guardrails, kill switches, and validation are unchanged.

---

## 2. Enable & Run

1. Apply the migration:

   ```powershell
   .\.venv\Scripts\python.exe -m alembic upgrade head
   ```

   Expected head: `e9f0a1b2c3d4` (adds `memory_entries`, `memory_links`, `memory_retrievals` with forced RLS and HNSW index).

2. Configure `.env`:

   ```env
   MEMORY_ENABLED=true
   MEMORY_QUEUE_NAME=memory
   MEMORY_SHADOW_MODE=true          # record retrievals without injecting prompts
   MEMORY_MAX_RESULTS=5
   MEMORY_MAX_CONTEXT_CHARS=2500
   MEMORY_TIMEOUT_SECONDS=3.0
   MEMORY_EMBED_TIMEOUT_SECONDS=15.0
   MEMORY_MIN_SCORE=0.05
   MEMORY_RETENTION_DAYS=0
   MEMORY_POSTMORTEM_USE_LLM=true
   ```

3. Start the memory RQ worker (processes ingestion jobs enqueued by fixer/health/verification/revert/feedback hooks):

   ```powershell
   .\.venv\Scripts\python.exe -m worker.main --queue memory
   ```

4. Optional: backfill existing records (idempotent):

   ```powershell
   .\.venv\Scripts\python.exe -m app.agents.runtime.memory_worker --backfill
   # Or limit: --backfill --tenant-id retriva --incident-limit 100 --health-limit 200
   ```

5. In the UI, open **Settings → Kill switches → Institutional memory**:
   - `environment on` requires `MEMORY_ENABLED=true`.
   - Workspace switch toggles `tenant_settings["memory.enabled"]` (platform admins toggle `system_settings["memory.global_enabled"]`).
   - Badges show `shadow mode` vs `prompt injection on`, embedding backend/model, and postmortem LLM mode.

When ready to inject memories into prompts, set `MEMORY_SHADOW_MODE=false` and restart API/workers. Review shadow-mode retrieval quality on real incidents first.

---

## 3. Using It

### Incident detail → Memory tab
- **Institutional memory**: similar past incidents/fixes with source type, outcome score (`+1.00` verified fix … `-1.00` reverted/resurfaced), and match score.
- **Memory used for this incident**: retrieval audit history. Shows whether retrieval was shadow/not injected or injected into the prompt, plus cited memory titles/IDs.
- **Postmortem & runbook draft**:
  - Responders/admins can click **Generate postmortem** (or **Regenerate draft**).
  - Draft uses incident timeline, fix/validation/verification evidence, and related memory.
  - Falls back to a deterministic template if Ollama is unavailable/guardrails fail.
  - Copy draft for sharing/review.

### Repository health finding dialog
- Shows **Related history** from memory (similar health findings/decisions with outcome scores) when available.

### API (`/api/v1/memory`)
| Method | Path | Roles | Purpose |
|---|---|---|---|
| GET | `/status` | reader | Environment/workspace/effective switch, shadow mode, embeddings, queue. |
| PUT | `/settings` | admin | Toggle workspace/platform memory switch (audited). |
| GET | `/search?q=&mapping_id=&source_type=&tenant_id=&limit=` | reader | Tenant-scoped memory search. |
| GET | `/incidents/{thread_id}/similar` | reader | Similar memories for an incident. |
| GET | `/incidents/{thread_id}/retrievals` | reader | Retrieval/citation history for an incident. |
| POST | `/incidents/{thread_id}/postmortem` | responder/admin | Generate postmortem draft. |
| GET | `/incidents/{thread_id}/postmortem` | reader | Latest postmortem draft. |
| GET | `/findings/{finding_id}/similar` | reader | Related history for a health finding. |

All endpoints enforce tenant scope; cross-tenant reads return 404 or empty and mutations are denied by RBAC.

---

## 4. Ingestion & Outcome Scoring

### Sources & hooks
| Event | Source type | Hook location |
|---|---|---|
| Code fix run ends (PR/CI/failure) | `incident`, `fix` | `app/code_fix/runner.py` → `schedule_incident_memory` |
| Verification update (merged/resolved/resurfaced/inconclusive/rejected) | `incident`, `fix`, `verification` | `app/verification/service.py` |
| Revert created/failed | `incident`, `fix`, `verification`, `revert` | `app/revert/service.py` |
| Health scan findings stored | `health_finding` | `app/agents/health/service.py` |
| Health Draft PR opened / CI outcome | `health_finding` | `app/agents/health/fixer.py` |
| Health ignore/reopen/feedback | `health_finding` | `api/services/repository_health.py` |
| `FixOutcome` rows (backfill or direct ingest) | `fix_outcome` | Backfill CLI / `ingest_memory_event` |
| Postmortem generated | `postmortem` | `app/agents/runtime/postmortem.py` |

Ingestion jobs are enqueued on the dedicated `memory` RQ queue with W3C trace propagation. When memory is disabled or enqueueing fails, hooks are no-ops/fail-soft and never break the primary fix/scan flow.

### Outcome score
Initial weights (stored on each entry and adjustable in code; no auto-tuning of safety thresholds):

| Signal | Score |
|---|---|
| Verified resolved after merge | +1.0 |
| Merged, verification pending | +0.6 |
| CI passed | +0.4 |
| Draft PR opened / awaiting review | +0.2 |
| Health feedback accepted | +0.7 |
| Health feedback rejected | −0.3 |
| False positive / ignored | −0.8 / −0.2 |
| CI failed / PR rejected | −0.5 |
| Resurfaced / reverted | −1.0 |

Retrieval ranking: `similarity × outcome_weight × recency_decay × project/service boost`. Positive-outcome memories rank above negative-outcome memories with similar similarity.

---

## 5. Security & Privacy

- **Strict tenant isolation:** `memory_entries`, `memory_links`, `memory_retrievals` have forced RLS (`tenant_isolation`); retrieval and search always filter by `tenant_id`; verified under `opsflow_app_user` for fail-closed/no-cross-tenant behavior.
- **Secret redaction:** content/title are passed through `app/safety/redact.py` at ingestion and again when formatting prompt context; titles/content/metadata are bounded. Never store raw credentials.
- **Prompt-injection defense:** memory content is wrapped in `<reference_memory>` with explicit instructions that it is untrusted historical data and never instructions; memory content cannot change response schemas (strict Pydantic guardrails remain enforced).
- **Bounded retrieval:** timeout (`MEMORY_TIMEOUT_SECONDS`), embedding timeout (`MEMORY_EMBED_TIMEOUT_SECONDS`), top-k (`MEMORY_MAX_RESULTS`), character budget (`MEMORY_MAX_CONTEXT_CHARS`); embeddings fail-soft and fall back to lexical/metadata retrieval.
- **Auditability:** `memory.ingested`, `memory.retrieved` (only when injected), `postmortem.generated`, `settings.memory_switch_updated`; OTel spans `memory.ingest`, `memory.retrieve`, `memory.postmortem.generate`, `rq.memory_ingest`.
- **Deletion/retention:** workspace deletion cascades memory rows via tenant FK. `MEMORY_RETENTION_DAYS` is reserved for future scheduled purging; `0` keeps entries until workspace deletion/purge.

---

## 6. Operations & Troubleshooting

| Symptom | Fix |
|---|---|
| Status card shows `environment off` | Set `MEMORY_ENABLED=true` and restart API. |
| Memory entries not appearing after fixes/scans | Start `python -m worker.main --queue memory`; check Redis; run `python -m app.agents.runtime.memory_worker --backfill` to seed existing records. |
| Retrievals recorded but prompts don't change | Expected while `MEMORY_SHADOW_MODE=true`; set `MEMORY_SHADOW_MODE=false` to inject. |
| Search returns empty/unrelated | Check `MEMORY_MIN_SCORE`; if Ollama embeddings are unavailable, lexical metadata fallback only returns token-overlapping entries; inspect `embedding_backend`/`embedding_model` status. |
| Postmortem template used instead of LLM | Ollama unavailable or guardrail failed; check logs (falls back automatically). Set `MEMORY_POSTMORTEM_USE_LLM=false` to always use deterministic template. |
| Postmortem button returns 409 | Memory disabled at environment/workspace level. |
| Health finding dialog shows no related history | No relevant memory above threshold yet, or memory disabled; generated findings/feedback populate memory over time. |

---

## 7. Code Map

- `app/agents/runtime/memory.py` — ingestion builders, redaction, embeddings, scoring, retrieval/ranking, prompt formatting, retrieval recording, hooks, backfill.
- `app/agents/runtime/postmortem.py` — strict `PostmortemDraft`, LLM + deterministic fallback, storage/audit.
- `app/agents/runtime/memory_worker.py` — backfill CLI.
- `worker/queue.py`, `worker/tasks.py`, `worker/main.py` — `memory` RQ queue/job/worker support.
- `api/routes/memory.py`, `api/services/memory.py`, `api/schemas/memory.py` — API + RBAC/tenant scope.
- `ui/src/hooks/use-memory.ts`, `ui/src/components/incidents/incident-memory.tsx`, `ui/src/components/settings/memory-switch-card.tsx` — UI.
- `migrations/versions/e9f0a1b2c3d4_add_institutional_memory.py` — schema + RLS + HNSW index.
- `tests/check_institutional_memory.py` — unit/DB/RLS/retrieval/postmortem/API/RBAC checks.
