from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Any

from ingestion.code_alert_schema import CodeAlertMessage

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


def _as_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def should_forward(record: dict[str, Any]) -> bool:
    level = str(record.get("level", "")).upper()
    status_code = _as_int(record.get("status_code"))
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
    if not line or line != line.lstrip():
        return None
    return _EXCEPTION_LINE.match(line.strip())


def parse_raw_log(message_text: str) -> dict[str, Any] | None:
    """Normalize a non-JSON line into the alert record shape."""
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
            **metadata,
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
            **metadata,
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
            **metadata,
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
            **metadata,
            "source_format": "raw",
            "raw_log": text,
        }

    return None


def parse_message(message: str) -> dict[str, Any] | None:
    """Parse one CloudWatch message into an error record, or return None."""
    try:
        record = json.loads(message)
    except (TypeError, json.JSONDecodeError):
        return parse_raw_log(message)

    if not isinstance(record, dict):
        return None
    if (
        "log" in record
        and not any(
            key in record
            for key in ("level", "status_code", "error_class", "stack_trace")
        )
    ):
        return parse_raw_log(str(record.get("log") or ""))
    return record if should_forward(record) else None


def build_alert(
    record: dict[str, Any],
    *,
    tenant_id: str,
    service: str,
    environment: str,
    log_group: str,
    log_stream: str,
    event_id: str,
    event_timestamp_ms: int,
) -> CodeAlertMessage | None:
    if not should_forward(record):
        return None

    file_path, line_number = _stack_location(record)
    error_class = str(
        record.get("error_class")
        or record.get("exception_type")
        or record.get("error")
        or ""
    )
    level = str(record.get("level", "ERROR")).upper()
    message = str(record.get("message", ""))[:4_000]
    stack_trace = str(
        record.get("stack_trace") or record.get("traceback") or ""
    )[:32_000]
    commit_sha = str(
        record.get("commit_sha")
        or record.get("git_commit_sha")
        or record.get("revision")
        or ""
    ).strip()
    request_id = str(record.get("request_id") or "")
    trace_id = str(
        record.get("trace_id")
        or record.get("request_id")
        or record.get("aws_request_id")
        or ""
    )
    occurred_at = (
        datetime.fromtimestamp(event_timestamp_ms / 1000, tz=timezone.utc)
        if event_timestamp_ms
        else datetime.now(timezone.utc)
    )
    analysis_only = not (commit_sha and file_path and line_number)
    return CodeAlertMessage(
        source="cloudwatch",
        tenant_id=tenant_id,
        service=service,
        environment=environment,
        log_group=log_group,
        log_stream=log_stream,
        event_id=event_id,
        timestamp=occurred_at,
        commit_sha=commit_sha,
        level=level,
        status_code=_as_int(record.get("status_code")),
        error_class=error_class,
        message=message,
        stack_trace=stack_trace,
        file=file_path,
        line=line_number,
        trace_id=trace_id,
        request_id=request_id,
        source_format=str(record.get("source_format") or "json"),
        raw_log=str(record.get("raw_log") or "")[:32_000],
        analysis_only=analysis_only,
    )


__all__ = [
    "build_alert",
    "parse_message",
    "parse_raw_log",
    "should_forward",
]
