"""CloudWatch Logs subscription-filter forwarder.

Decodes the gzip/base64 awslogs payload, filters real application errors, and
enqueues one compact JSON message per error to the OpsFlow alerts SQS queue.
No mock or synthetic events are generated here.
"""

from __future__ import annotations

import base64
import gzip
import hashlib
import json
import os
import re
from datetime import datetime, timezone
from typing import Any

import boto3
from botocore.exceptions import ClientError

try:
    from trace_context import generate_traceparent, parse_traceparent
except ImportError:  # Local repo/tests import path
    from observability.trace_context import generate_traceparent, parse_traceparent

SQS = boto3.client("sqs")
QUEUE_URL = os.environ["ALERT_QUEUE_URL"]
DEFAULT_TENANT_ID = os.environ.get("DEFAULT_TENANT_ID", "default")
ENVIRONMENT = os.environ.get("ENVIRONMENT", "unknown")
SERVICE_NAME = os.environ.get("SERVICE_NAME", "")
SERVICE_LOG_GROUP_MAP = json.loads(os.environ.get("SERVICE_LOG_GROUP_MAP") or "{}")

_ERROR_LEVELS = {"ERROR", "CRITICAL", "FATAL", "EXCEPTION"}
_STACK_LOCATION = re.compile(r'File "([^"]+)", line (\d+)')
_RAW_LEVEL = re.compile(
    r"^\s*(?:\[[^\]]+\]\s*)?(ERROR|CRITICAL|FATAL|EXCEPTION)\b[:\s-]*(.*)$",
    re.IGNORECASE,
)
_UVICORN_ACCESS = re.compile(
    r'"(?P<method>[A-Z]+)\s+(?P<path>[^"\s]+)\s+HTTP/[^"]+"\s+(?P<status>\d{3})'
)
_EXCEPTION_LINE = re.compile(
    r"^(?P<error_class>(?:[A-Za-z_][\w.]*)?"
    r"(?:Error|Exception|Warning|Interrupt|Exit|Fault|Timeout|Failure))"
    r"(?::\s*(?P<message>.*))?$"
)
_COMMIT_SHA = re.compile(
    r"\b(?:commit_sha|git_commit_sha|revision)[=:]\s*[\"']?([0-9a-f]{7,40})",
    re.IGNORECASE,
)
_REQUEST_ID = re.compile(r"\brequest_id[=:]\s*[\"']?([\w-]+)", re.IGNORECASE)
_TRACE_ID = re.compile(r"\btrace_id[=:]\s*[\"']?([\w-]+)", re.IGNORECASE)
_MAX_BODY_BYTES = 240_000
_MAX_STACK_CHARS = 32_000
_MAX_MESSAGE_CHARS = 4_000


def decode_cloudwatch_payload(event: dict[str, Any]) -> dict[str, Any]:
    encoded = event["awslogs"]["data"]
    compressed = base64.b64decode(encoded)
    return json.loads(gzip.decompress(compressed))


def _as_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def should_forward(record: dict[str, Any]) -> bool:
    level = str(record.get("level", "")).upper()
    status_code = _as_int(record.get("status_code"))
    message = str(record.get("message", ""))
    path = str(record.get("path", ""))

    if path in {"/health", "/healthz", "/readyz"} and status_code < 500:
        return False
    if level in _ERROR_LEVELS:
        return True
    return status_code >= 500


def _stack_location(record: dict[str, Any]) -> tuple[str, int]:
    file_path = str(record.get("file") or record.get("file_path") or "")
    line_number = _as_int(record.get("line") or record.get("line_number"))
    if file_path:
        return file_path, line_number

    stack = str(record.get("stack_trace") or record.get("traceback") or "")
    match = _STACK_LOCATION.search(stack)
    if match:
        return match.group(1), int(match.group(2))
    return "", 0


def _last_stack_location(text: str) -> tuple[str, int]:
    """Return the deepest Python frame in a traceback block."""
    matches = list(_STACK_LOCATION.finditer(text))
    if not matches:
        return "", 0
    match = matches[-1]
    return match.group(1), int(match.group(2))


def _raw_metadata(text: str) -> dict[str, str]:
    commit_sha = _COMMIT_SHA.search(text)
    request_id = _REQUEST_ID.search(text)
    trace_id = _TRACE_ID.search(text)
    return {
        "commit_sha": commit_sha.group(1) if commit_sha else "",
        "request_id": request_id.group(1) if request_id else "",
        "trace_id": trace_id.group(1) if trace_id else "",
    }


def _raw_exception_line(line: str) -> re.Match[str] | None:
    """Match a Python exception line, ignoring indented traceback source lines."""
    if not line or line != line.lstrip():
        return None
    return _EXCEPTION_LINE.match(line.strip())


def parse_raw_log(message_text: str) -> dict[str, Any] | None:
    """Normalize a non-JSON CloudWatch line into the alert record shape.

    Handles Python tracebacks, uvicorn 5xx access lines, and plain error logs.
    Returns ``None`` for lines that are not errors, so the caller can skip noise.
    """
    text = str(message_text or "").strip()
    if not text:
        return None

    metadata = _raw_metadata(text)

    if "Traceback (most recent call last):" in text:
        exception_match = None
        exception_line = ""
        for line in reversed(text.splitlines()):
            if not line.strip():
                continue
            match = _raw_exception_line(line)
            if match is not None:
                exception_match = match
                exception_line = line.strip()
                break
        if exception_match is None:
            return None
        file_path, line_number = _last_stack_location(text)
        return {
            "level": "ERROR",
            "status_code": 0,
            "path": "",
            "error_class": exception_match.group("error_class"),
            "message": exception_line,
            "stack_trace": text,
            "file": file_path,
            "line": line_number,
            "commit_sha": metadata["commit_sha"],
            "request_id": metadata["request_id"],
            "trace_id": metadata["trace_id"],
            "source_format": "raw",
            "raw_log": text,
        }

    access = _UVICORN_ACCESS.search(text)
    if access is not None:
        status_code = _as_int(access.group("status"))
        if status_code < 500:
            return None
        return {
            "level": "ERROR",
            "status_code": status_code,
            "path": access.group("path"),
            "error_class": "HTTPError",
            "message": text,
            "stack_trace": "",
            "file": "",
            "line": 0,
            "commit_sha": metadata["commit_sha"],
            "request_id": metadata["request_id"],
            "trace_id": metadata["trace_id"],
            "source_format": "raw",
            "raw_log": text,
        }

    level_match = _RAW_LEVEL.match(text)
    if level_match is not None:
        summary = level_match.group(2).strip() or text
        exception_match = _EXCEPTION_LINE.match(summary)
        file_path, line_number = _last_stack_location(text)
        return {
            "level": level_match.group(1).upper(),
            "status_code": 0,
            "path": "",
            "error_class": (
                exception_match.group("error_class") if exception_match else ""
            ),
            "message": summary,
            "stack_trace": "",
            "file": file_path,
            "line": line_number,
            "commit_sha": metadata["commit_sha"],
            "request_id": metadata["request_id"],
            "trace_id": metadata["trace_id"],
            "source_format": "raw",
            "raw_log": text,
        }

    exception_match = _EXCEPTION_LINE.match(text)
    if exception_match is not None:
        file_path, line_number = _last_stack_location(text)
        return {
            "level": "ERROR",
            "status_code": 0,
            "path": "",
            "error_class": exception_match.group("error_class"),
            "message": text,
            "stack_trace": "",
            "file": file_path,
            "line": line_number,
            "commit_sha": metadata["commit_sha"],
            "request_id": metadata["request_id"],
            "trace_id": metadata["trace_id"],
            "source_format": "raw",
            "raw_log": text,
        }

    return None


def _service_name(record: dict[str, Any], log_group: str) -> str:
    """Resolve service from trusted Lambda/log-group config, not raw logs."""
    _ = record
    if log_group in SERVICE_LOG_GROUP_MAP:
        return str(SERVICE_LOG_GROUP_MAP[log_group])
    if SERVICE_NAME:
        return SERVICE_NAME
    return log_group.rsplit("/", 1)[-1]


def build_alert_message(
    record: dict[str, Any],
    payload: dict[str, Any],
    log_event: dict[str, Any],
    service: str,
    *,
    tenant_id: str | None = None,
    environment: str | None = None,
    traceparent: str | None = None,
    tracestate: str | None = None,
) -> dict[str, Any]:
    file_path, line_number = _stack_location(record)
    error_class = str(
        record.get("error_class")
        or record.get("exception_type")
        or record.get("error")
        or ""
    )
    level = str(record.get("level", "ERROR")).upper()
    message = str(record.get("message", ""))[:_MAX_MESSAGE_CHARS]
    stack_trace = str(
        record.get("stack_trace") or record.get("traceback") or ""
    )[:_MAX_STACK_CHARS]
    source_format = str(record.get("source_format") or "json")
    raw_log = str(record.get("raw_log") or "")[:_MAX_STACK_CHARS]
    commit_sha = str(
        record.get("commit_sha")
        or record.get("git_commit_sha")
        or record.get("revision")
        or ""
    ).strip()
    trusted_tenant_id = str(tenant_id if tenant_id is not None else DEFAULT_TENANT_ID)
    trusted_environment = str(environment if environment is not None else ENVIRONMENT)
    request_id = str(record.get("request_id") or "")
    trace_id = str(
        record.get("trace_id")
        or record.get("request_id")
        or record.get("aws_request_id")
        or ""
    )
    timestamp_ms = _as_int(log_event.get("timestamp"))
    occurred_at = (
        datetime.fromtimestamp(timestamp_ms / 1000, tz=timezone.utc).isoformat()
        if timestamp_ms
        else datetime.now(timezone.utc).isoformat()
    )
    fingerprint = f"{service}|{error_class}|{file_path}|{line_number}"
    dedupe_key = hashlib.sha256(
        json.dumps(
            {
                "tenant_id": trusted_tenant_id,
                "service": service,
                "commit_sha": commit_sha,
                "error_class": error_class,
                "file": file_path,
                "line": line_number,
                "message": message,
            },
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()

    return {
        "schema_version": "1.0",
        "source": "cloudwatch",
        "tenant_id": trusted_tenant_id,
        "service": service,
        "environment": trusted_environment,
        "log_group": payload.get("logGroup", ""),
        "log_stream": payload.get("logStream", ""),
        "event_id": str(log_event.get("id") or ""),
        "timestamp": occurred_at,
        "commit_sha": commit_sha,
        "level": level,
        "status_code": _as_int(record.get("status_code")),
        "error_class": error_class,
        "message": message,
        "stack_trace": stack_trace,
        "file": file_path,
        "line": line_number,
        "trace_id": trace_id,
        "traceparent": traceparent or "",
        "tracestate": tracestate or "",
        "request_id": request_id,
        "fingerprint": fingerprint,
        "dedupe_key": dedupe_key,
        "source_format": source_format,
        "raw_log": raw_log,
        "analysis_only": not (commit_sha and file_path and line_number),
    }


def _message_attributes(message: dict[str, Any]) -> dict[str, dict[str, str]]:
    attributes = {
        "schema_version": str(message["schema_version"]),
        "tenant_id": str(message["tenant_id"]),
        "service": str(message["service"]),
        "severity": str(message["level"]),
        "environment": str(message["environment"]),
        "analysis_only": str(message["analysis_only"]).lower(),
    }
    if message["commit_sha"]:
        attributes["commit_sha"] = str(message["commit_sha"])
    if message.get("traceparent"):
        attributes["traceparent"] = str(message["traceparent"])
    if message.get("tracestate"):
        attributes["tracestate"] = str(message["tracestate"])
    return {
        key: {"DataType": "String", "StringValue": value[:256]}
        for key, value in attributes.items()
    }


def _trace_context_for_payload(payload: dict[str, Any]) -> tuple[str, str]:
    incoming_trace_id: str | None = None
    tracestate = ""
    for log_event in payload.get("logEvents", [])[:20]:
        message_text = log_event.get("message", "")
        try:
            record = json.loads(message_text)
        except (TypeError, json.JSONDecodeError):
            continue
        if not isinstance(record, dict):
            continue
        parsed = parse_traceparent(record.get("traceparent"))
        if parsed is not None:
            incoming_trace_id = parsed.trace_id
        if isinstance(record.get("tracestate"), str) and record["tracestate"].strip():
            tracestate = record["tracestate"].strip()
        if incoming_trace_id is None:
            raw_trace_id = str(record.get("trace_id") or "").strip().lower()
            if re.match(r"^[0-9a-f]{32}$", raw_trace_id) and raw_trace_id != "0" * 32:
                incoming_trace_id = raw_trace_id
        if incoming_trace_id:
            break
    traceparent = (
        generate_traceparent(trace_id=incoming_trace_id)
        if incoming_trace_id
        else generate_traceparent()
    )
    return traceparent, tracestate


def _send_batch(messages: list[dict[str, Any]]) -> int:
    sent = 0
    for start in range(0, len(messages), 10):
        batch = messages[start : start + 10]
        entries = [
            {
                "Id": str(index),
                "MessageBody": json.dumps(message),
                "MessageAttributes": _message_attributes(message),
            }
            for index, message in enumerate(batch)
        ]
        try:
            response = SQS.send_message_batch(QueueUrl=QUEUE_URL, Entries=entries)
        except ClientError as exc:
            print(f"sqs batch failed: {exc}")
            continue
        for failure in response.get("Failed", []):
            print(f"sqs message failed: {failure}")
        sent += len(response.get("Successful", []))
    return sent


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    payload = decode_cloudwatch_payload(event)
    if payload.get("messageType") == "CONTROL_MESSAGE":
        return {"forwarded": 0, "reason": "control_message"}

    log_group = str(payload.get("logGroup", ""))
    messages: list[dict[str, Any]] = []
    service = SERVICE_NAME
    pending_traceback: list[str] = []
    pending_traceback_event: dict[str, Any] | None = None
    pending_raw: tuple[str, dict[str, Any]] | None = None
    traceparent, tracestate = _trace_context_for_payload(payload)

    def append(record: dict[str, Any], log_event: dict[str, Any]) -> None:
        nonlocal service
        if not should_forward(record):
            return
        service = _service_name(record, log_group)
        message = build_alert_message(
            record,
            payload,
            log_event,
            service,
            traceparent=traceparent,
            tracestate=tracestate,
        )
        body_size = len(json.dumps(message).encode("utf-8"))
        if body_size > _MAX_BODY_BYTES:
            message["stack_trace"] = message["stack_trace"][:8_000]
            message["message"] = message["message"][:1_000]
        messages.append(message)

    def flush_traceback() -> None:
        nonlocal pending_traceback, pending_traceback_event
        if not pending_traceback:
            return
        block = "\n".join(pending_traceback)
        log_event = pending_traceback_event or {}
        pending_traceback = []
        pending_traceback_event = None
        record = parse_raw_log(block)
        if record is not None:
            append(record, log_event)

    def flush_raw() -> None:
        nonlocal pending_raw
        if pending_raw is not None:
            text, log_event = pending_raw
            pending_raw = None
            record = parse_raw_log(text)
            if record is not None:
                append(record, log_event)
        flush_traceback()

    for log_event in payload.get("logEvents", []):
        message_text = log_event.get("message", "")
        try:
            record = json.loads(message_text)
        except (TypeError, json.JSONDecodeError):
            record = None

        if isinstance(record, dict):
            flush_raw()
            if (
                "log" in record
                and not any(
                    key in record
                    for key in ("level", "status_code", "error_class", "stack_trace")
                )
            ):
                raw_record = parse_raw_log(str(record.get("log") or ""))
                if raw_record is not None:
                    append(raw_record, log_event)
                continue
            append(record, log_event)
            continue

        raw_text = str(message_text or "").strip()
        if not raw_text:
            continue

        if pending_raw is not None:
            pending_text, pending_event = pending_raw
            if raw_text.startswith("Traceback (most recent call last):"):
                pending_traceback = [pending_text, raw_text]
                pending_traceback_event = log_event
                pending_raw = None
                continue
            pending_raw = None
            pending_record = parse_raw_log(pending_text)
            if pending_record is not None:
                append(pending_record, pending_event)

        if raw_text.startswith("Traceback (most recent call last):"):
            flush_traceback()
            pending_traceback = [raw_text]
            pending_traceback_event = log_event
            continue

        if pending_traceback:
            pending_traceback.append(raw_text)
            pending_traceback_event = log_event
            if _raw_exception_line(raw_text) is not None:
                flush_traceback()
            continue

        if _RAW_LEVEL.match(raw_text) is not None:
            pending_raw = (raw_text, log_event)
            continue

        raw_record = parse_raw_log(raw_text)
        if raw_record is not None:
            append(raw_record, log_event)

    flush_raw()

    forwarded = _send_batch(messages)
    print(
        json.dumps(
            {
                "forwarded": forwarded,
                "service": service,
                "log_group": log_group,
                "trace_id": traceparent.split("-")[1] if traceparent else "",
            }
        )
    )
    return {"forwarded": forwarded}
