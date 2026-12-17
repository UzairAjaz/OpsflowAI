# 03 — Log Requirements

OpsFlow is only as precise as the log event it receives. The production contract is **one JSON object per line** with the fields below. The CloudWatch subscription filter forwards `ERROR` and `CRITICAL` records; the Lambda forwarder also forwards HTTP 5xx access records when it sees them.

## Why structured JSON

- CloudWatch can filter on JSON fields such as `$.level`.
- The Lambda forwarder can read `error_class`, `file`, `line`, `commit_sha`, and `stack_trace` without brittle string parsing.
- The incident can carry the exact deployed commit and file location.
- Environment routing can use the real `environment` and `log_group` values.

Non-JSON tracebacks are partially supported by `lambda/cloudwatch_forwarder/handler.py`, but structured JSON is the reliable path.

## Required fields

The wire contract is defined by `ingestion/code_alert_schema.py`. Use these exact keys. Several common aliases are accepted by the Lambda forwarder.

| Purpose | Wire field | Type | Required | Example | Notes |
|---|---|---|---|---|---|
| Severity | `level` | string | Yes* | `"ERROR"` | `ERROR`, `CRITICAL`, `FATAL`, or `EXCEPTION`; a 5xx `status_code` is also forwarded |
| Human-readable error | `message` | string | Yes | `"ZeroDivisionError: division by zero"` | Used in incident summaries, PR titles, and evidence |
| Exception class | `error_class` | string | Yes | `"ZeroDivisionError"` | Accepts `exception_type` or `error` |
| Source file | `file` | string | Yes** | `"app/projected_cost.py"` | Accepts `file_path`; repository-relative if possible |
| Source line | `line` | integer | Yes** | `6` | Accepts `line_number`; 1-based |
| Deployed commit | `commit_sha` | string | Yes** | `"557299f"` | Accepts `git_commit_sha` or `revision`; missing forces analysis-only |
| Traceback | `stack_trace` | string | Recommended | `"Traceback ..."` | Accepts `traceback`; used to infer file/line when absent |
| Service | `service` | string | Yes*** | `"retriva-api"` | Must match the project profile; write `service`, not `service_name` |
| Environment | `environment` | string | Recommended | `"prod"` | Used for environment routing |
| Log group | `log_group` | string | Injected | `"/opsflow/api-prod"` | Taken from the CloudWatch payload by the Lambda; not required from the app |
| Tenant | `tenant_id` | string | Optional | `"retriva"` | Defaults to the Lambda `DEFAULT_TENANT_ID` |
| HTTP status | `status_code` | integer | Optional | `500` | 5xx responses are forwarded even without an error level |

\* If `level` is absent, a 5xx `status_code` can still trigger forwarding.  
\*\* Missing `commit_sha`, `file`, or `line` makes the Lambda set `analysis_only=true`; no code fix is attempted.  
\*\*\* The Lambda falls back to its `SERVICE_NAME` environment variable or the log-group suffix if `service` is absent.

### Logger naming note

If your application emits `service_name`, `file_path`, or `line_number`, normalize them before publishing:

```python
record["service"] = record.pop("service_name", os.getenv("SERVICE_NAME", ""))
record["file"] = record.get("file") or record.get("file_path", "")
record["line"] = record.get("line") or record.get("line_number", 0)
```

## Full JSON example

```json
{
  "level": "ERROR",
  "message": "ZeroDivisionError: division by zero",
  "error_class": "ZeroDivisionError",
  "file": "app/projected_cost.py",
  "line": 6,
  "commit_sha": "557299f",
  "stack_trace": "Traceback (most recent call last):\n  File \"/app/app/projected_cost.py\", line 6, in projected_cost\n    return total_cost_usd / months\nZeroDivisionError: division by zero",
  "service": "retriva-api",
  "environment": "staging",
  "tenant_id": "retriva",
  "status_code": 500,
  "request_id": "req-8f2c1a",
  "trace_id": "trace-8f2c1a"
}
```

The Lambda adds `log_group`, `log_stream`, `event_id`, `timestamp`, `fingerprint`, `dedupe_key`, and `analysis_only` before publishing to SQS.

## FastAPI middleware example

```python
import json
import logging
import os
import sys
import traceback

from fastapi import FastAPI, Request

logger = logging.getLogger("app.errors")
logger.setLevel(logging.INFO)
handler = logging.StreamHandler(sys.stdout)
handler.setFormatter(logging.Formatter("%(message)s"))
logger.addHandler(handler)

app = FastAPI()


def emit_error(**fields: object) -> None:
    logger.error(json.dumps(fields, default=str))


@app.middleware("http")
async def structured_error_logging(request: Request, call_next):
    try:
        response = await call_next(request)
    except Exception as exc:
        frame = traceback.extract_tb(exc.__traceback__)[-1]
        emit_error(
            level="ERROR",
            message=str(exc),
            error_class=exc.__class__.__name__,
            file=frame.filename,
            line=frame.lineno,
            commit_sha=os.getenv("GIT_COMMIT_SHA", ""),
            stack_trace=traceback.format_exc(),
            service=os.getenv("SERVICE_NAME", "retriva-api"),
            environment=os.getenv("ENVIRONMENT", "staging"),
            status_code=500,
            request_id=request.headers.get("x-request-id", ""),
        )
        raise

    if response.status_code >= 500:
        emit_error(
            level="ERROR",
            message=f"HTTP {response.status_code}",
            error_class="HTTPError",
            file="",
            line=0,
            commit_sha=os.getenv("GIT_COMMIT_SHA", ""),
            stack_trace="",
            service=os.getenv("SERVICE_NAME", "retriva-api"),
            environment=os.getenv("ENVIRONMENT", "staging"),
            status_code=response.status_code,
            request_id=request.headers.get("x-request-id", ""),
        )
    return response
```

Do not pretty-print the JSON. CloudWatch and the Lambda forwarder expect one record per line. If you use Loguru, the same contract applies; OpsFlow's own `observability/logging.py` writes JSON and merges bound fields into the payload.

## Missing-field impact

| Missing field | Consequence |
|---|---|
| `commit_sha` | Incident is analysis-only; no code can be fetched at the deployed revision |
| `file` or `line` | Incident is analysis-only; the model cannot target the failing location |
| `stack_trace` | Lower-confidence diagnosis; file/line inference may fail |
| `service` | Project lookup may fail or fall back to the Lambda environment/log-group suffix |
| `environment` | Environment matching cannot be used; exact log-group routes and fallback still work |
| `level` / `status_code` | The subscription filter may drop the event before it reaches OpsFlow |
| `log_group` | Environment routes cannot match; the Lambda normally injects this reliably |

## CloudWatch filter

`deploy/aws-zero-cost/03-lambda.sh` installs this subscription filter:

```text
{ ($.level = "ERROR" || $.level = "CRITICAL") }
```

Keep the JSON field name `level` stable; otherwise update the filter in the deployment script.

## Related guides

- Route log groups to branches: [Environment Routing](./06-environment-routing.md)
- Debug missing fields: [Troubleshooting](./09-troubleshooting.md)
