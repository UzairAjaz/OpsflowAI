# 11 — Per-Tenant CloudWatch Ingestion

Phase 3 adds a local ingestion worker that polls each project's CloudWatch log
groups through the project's encrypted AWS credential.

## Ingestion modes

| Mode | Behavior |
|---|---|
| `cloudwatch_poll` | The local worker assumes the project role or uses its access key, reads CloudWatch Logs, and creates incidents |
| `legacy_sqs` | The existing single-account CloudWatch → Lambda → SQS path |

Existing projects were migrated to `legacy_sqs`. New projects created through
the setup wizard default to `cloudwatch_poll`.

## Run the worker

```powershell
# Continuous polling
.\.venv\Scripts\python.exe -m worker.ingestion.cloudwatch_worker

# One pass, ingest only, no code fixes
.\.venv\Scripts\python.exe -m worker.ingestion.cloudwatch_worker --once --skip-fix

# Limit to one workspace
.\.venv\Scripts\python.exe -m worker.ingestion.cloudwatch_worker --once --tenant retriva
```

The worker:

1. Finds active environment routes whose project uses `cloudwatch_poll`.
2. Loads the project's encrypted AWS credential.
3. Starts at the route cursor or the initial lookback window.
4. Calls CloudWatch `FilterLogEvents` with an error-level filter, following
   `nextToken` until every page in the window has been fetched.
5. Parses structured JSON and raw error records.
6. Deduplicates and ingests incidents through the existing ingestion path.
7. Dispatches code fixes in a bounded thread pool unless `--skip-fix` is set.
8. Advances the cursor only after a clean poll with successfully ingested
   events, then updates the project ingestion status.

The worker checks the platform kill switch before fetching tenant routes. When
it is active (environment master off or the platform `code_fix.global_enabled`
setting disabled), the worker sleeps or exits on `--once` without processing
tenant runs.

## Cursor and dedupe

`ingestion_cursors` stores one row per environment route:

- `last_event_timestamp`
- `last_event_id`
- `last_polled_at`

The worker starts two seconds before the last timestamp to protect against
ordering gaps. Duplicate deliveries are collapsed by the existing
`ProcessedAlert` dedupe key. The cursor is not advanced when any event fails to
process, and an empty poll never jumps `last_event_timestamp` to "now", so logs
cannot be skipped by a failed or empty poll.

## Project status

`repository_mappings` now tracks:

- `ingestion_mode`
- `ingestion_status` (`pending`, `ok`, `error`, `missing_credentials`, `legacy`)
- `ingestion_last_error`
- `last_ingested_at`

The Projects page displays the status and last sync.

## Verification routing

The verification worker now uses:

- the incident's `log_group` (falling back to the project/global log group);
- the project's decrypted AWS credential;
- a filter pattern covering `ERROR`, `CRITICAL`, `FATAL`, and `EXCEPTION`.

Legacy projects without stored credentials fall back to the platform AWS profile.

## Local fallback

`INGESTION_PLATFORM_FALLBACK=true` allows the local worker to use the platform
AWS profile when a project has no stored credential. This is useful for testing
the existing demo log group. It is rejected in production.

## GitHub installation IDs

Projects can optionally store a `github_installation_id`. The code-fix, revert,
and verification clients use it instead of the deployment-level installation.

## Distributed tracing

OpenTelemetry tracing follows an alert from ingestion through PR creation:

1. The CloudWatch Lambda forwarder creates/continues a W3C `traceparent` and
   includes `traceparent` and optional `tracestate` in SQS message attributes.
2. `SqsConsumer` requests SQS message attributes, extracts the remote context,
   and starts a `sqs.alert.process` consumer span. The legacy application
   `trace_id` field remains supported and is stored on incidents as a fallback.
3. API webhooks and RQ jobs pass `traceparent` through job kwargs; workers
   restore the remote context and create `rq.*` spans.
4. CloudWatch polling creates `cloudwatch.poll_route` / event spans, and
   `FixDispatcher` copies `contextvars` into its background threads so code-fix
   spans stay in the same trace.
5. Code-fix, graph/LLM, GitHub API, sandbox/test, verification, and revert
   steps emit child spans with safe metadata only (no secrets or auth headers).

Configuration:

```text
OTEL_ENABLED=false          # enable tracing
OTEL_EXPORTER=memory        # memory | console | otlp
OTEL_ENDPOINT=              # e.g. http://127.0.0.1:4318/v1/traces
OTEL_SERVICE_NAME=opsflow-ai
OTEL_TRACE_SAMPLE_RATIO=1.0
```

`memory` and `console` use synchronous span processors for local debugging and
tests. `otlp` uses the OTLP HTTP/protobuf exporter with `BatchSpanProcessor` and
is recommended for production/self-hosted collectors such as Grafana Tempo or
Jaeger. When tracing is disabled, tracing helpers are no-ops and the existing
application `trace_id` behavior is unchanged.

## Current limitations

- Only `cloudwatch_poll` is implemented; the one-click tenant connector is a
  later phase.
- Per-tenant queue fairness and rate limiting are still handled by the existing
  local worker model.
- Role assumption requires the OpsFlow platform identity to have
  `sts:AssumeRole` permission on the tenant role.

## Real-resource testing

A minimal real AWS test was run against the existing `/opsflow/retriva-api` log
group and `opsflow-alerts` queue. It wrote one structured error event, polled it
once with code fixes disabled, verified the incident and cursor, drained the
resulting SQS message, removed the test tenant, and deleted the test log stream.
No AWS infrastructure was provisioned.
