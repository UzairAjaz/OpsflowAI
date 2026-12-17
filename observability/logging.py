from __future__ import annotations

import json
import sys
from typing import Any

from loguru import logger

def _active_trace_fields() -> dict[str, str]:
    try:
        from observability.tracing import (
            get_current_span_id,
            get_current_trace_id,
            is_tracing_enabled,
        )

        if not is_tracing_enabled():
            return {}
        fields: dict[str, str] = {}
        trace_id = get_current_trace_id()
        span_id = get_current_span_id()
        if trace_id:
            fields["trace_id"] = trace_id
        if span_id:
            fields["span_id"] = span_id
        return fields
    except Exception:
        return {}


def _json_sink(message: Any) -> None:

    record = message.record
    payload: dict[str, Any] = {
        "timestamp": record["time"].isoformat(),
        "level": record["level"].name,
        "message": record["message"],
        "logger": record["name"],
    }
    payload.update(_active_trace_fields())
    payload.update(record["extra"])
    if record["exception"] is not None:
        payload["exception"] = str(record["exception"])
    sys.stdout.write(json.dumps(payload, default=str) + "\n")
    sys.stdout.flush()

def configure_logging(level: str = "INFO") -> None:

    logger.remove()
    logger.add(_json_sink, level=level, backtrace=False, diagnose=False)

def get_logger(**fields: Any):

    return logger.bind(**fields)

__all__ = ["configure_logging", "get_logger", "logger"]
