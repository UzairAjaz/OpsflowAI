from __future__ import annotations

import json
import re
import secrets
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, Iterator

TRACEPARENT_HEADER = "traceparent"
TRACESTATE_HEADER = "tracestate"

_TRACEPARENT_RE = re.compile(
    r"^(?P<version>[0-9a-f]{2})-(?P<trace_id>[0-9a-f]{32})-"
    r"(?P<span_id>[0-9a-f]{16})-(?P<flags>[0-9a-f]{2})(?:-(?P<extra>.*))?$"
)
_HEX_32 = re.compile(r"^[0-9a-f]{32}$")
_HEX_16 = re.compile(r"^[0-9a-f]{16}$")


@dataclass(frozen=True)
class TraceParent:
    trace_id: str
    span_id: str
    trace_flags: str = "01"
    version: str = "00"

    @property
    def trace_flags_int(self) -> int:
        return int(self.trace_flags, 16)

    @property
    def sampled(self) -> bool:
        return bool(self.trace_flags_int & 0x01)


def is_valid_trace_id(value: str | None) -> bool:
    if not isinstance(value, str):
        return False
    normalized = value.strip().lower()
    return bool(_HEX_32.match(normalized)) and normalized != "0" * 32


def is_valid_span_id(value: str | None) -> bool:
    if not isinstance(value, str):
        return False
    normalized = value.strip().lower()
    return bool(_HEX_16.match(normalized)) and normalized != "0" * 16


def parse_traceparent(value: str | None) -> TraceParent | None:
    if not isinstance(value, str):
        return None
    candidate = value.strip().lower()
    match = _TRACEPARENT_RE.match(candidate)
    if match is None:
        return None
    version = match.group("version")
    trace_id = match.group("trace_id")
    span_id = match.group("span_id")
    flags = match.group("flags")
    if version == "ff":
        return None
    if not is_valid_trace_id(trace_id) or not is_valid_span_id(span_id):
        return None
    return TraceParent(
        trace_id=trace_id,
        span_id=span_id,
        trace_flags=flags,
        version=version,
    )


def format_traceparent(
    *,
    trace_id: str,
    span_id: str,
    trace_flags: int = 1,
) -> str:
    normalized_trace_id = str(trace_id).strip().lower()
    normalized_span_id = str(span_id).strip().lower()
    if not is_valid_trace_id(normalized_trace_id):
        raise ValueError("invalid W3C trace_id")
    if not is_valid_span_id(normalized_span_id):
        raise ValueError("invalid W3C span_id")
    flags = int(trace_flags) & 0xFF
    return f"00-{normalized_trace_id}-{normalized_span_id}-{flags:02x}"


def generate_traceparent(
    *,
    trace_id: str | None = None,
    trace_flags: int = 1,
) -> str:
    if trace_id is not None:
        normalized = str(trace_id).strip().lower()
        if not is_valid_trace_id(normalized):
            raise ValueError("invalid W3C trace_id")
        chosen_trace_id = normalized
    else:
        chosen_trace_id = secrets.token_hex(16)
    span_id = secrets.token_hex(8)
    return format_traceparent(
        trace_id=chosen_trace_id,
        span_id=span_id,
        trace_flags=trace_flags,
    )


def trace_id_from_carrier(carrier: dict[str, str] | None) -> str | None:
    if not isinstance(carrier, dict):
        return None
    raw = carrier.get(TRACEPARENT_HEADER) or carrier.get("Traceparent")
    parsed = parse_traceparent(raw)
    return parsed.trace_id if parsed is not None else None


def _string_attribute_value(value: Any) -> str | None:
    if isinstance(value, dict):
        for key in ("StringValue", "Value"):
            candidate = value.get(key)
            if isinstance(candidate, str) and candidate.strip():
                return candidate.strip()
        return None
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def carrier_from_sqs_attributes(attributes: Any) -> dict[str, str]:
    carrier: dict[str, str] = {}
    if not isinstance(attributes, dict):
        return carrier
    for key, raw_value in attributes.items():
        lowered = str(key).strip().lower()
        if lowered not in {TRACEPARENT_HEADER, TRACESTATE_HEADER}:
            continue
        value = _string_attribute_value(raw_value)
        if value:
            carrier[lowered] = value
    return carrier


def carrier_from_sqs_message(message: dict[str, Any] | None) -> dict[str, str]:
    if not isinstance(message, dict):
        return {}
    carrier = carrier_from_sqs_attributes(message.get("MessageAttributes"))
    if carrier:
        return carrier
    body = message.get("Body")
    if not isinstance(body, str):
        return {}
    try:
        payload = json.loads(body)
    except (TypeError, json.JSONDecodeError):
        return {}
    if not isinstance(payload, dict):
        return {}
    for key in (TRACEPARENT_HEADER, TRACESTATE_HEADER):
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            carrier[key] = value.strip()
    return carrier


def sqs_attributes_from_carrier(
    carrier: dict[str, str] | None,
) -> dict[str, dict[str, str]]:
    if not isinstance(carrier, dict):
        return {}
    attributes: dict[str, dict[str, str]] = {}
    for key in (TRACEPARENT_HEADER, TRACESTATE_HEADER):
        value = carrier.get(key)
        if isinstance(value, str) and value.strip():
            attributes[key] = {
                "DataType": "String",
                "StringValue": value.strip()[:256],
            }
    return attributes


def carrier_from_mapping(mapping: dict[str, Any] | None) -> dict[str, str]:
    carrier: dict[str, str] = {}
    if not isinstance(mapping, dict):
        return carrier
    for key in (TRACEPARENT_HEADER, TRACESTATE_HEADER):
        value = mapping.get(key)
        if isinstance(value, str) and value.strip():
            carrier[key] = value.strip()
    nested = mapping.get("trace_context")
    if isinstance(nested, dict):
        for key in (TRACEPARENT_HEADER, TRACESTATE_HEADER):
            if key in carrier:
                continue
            value = nested.get(key)
            if isinstance(value, str) and value.strip():
                carrier[key] = value.strip()
    return carrier


def carrier_from_rq_kwargs(kwargs: dict[str, Any] | None) -> dict[str, str]:
    return carrier_from_mapping(kwargs)


def rq_trace_kwargs(carrier: dict[str, str] | None = None) -> dict[str, str]:
    if not isinstance(carrier, dict) or not carrier:
        return {}
    result: dict[str, str] = {}
    for key in (TRACEPARENT_HEADER, TRACESTATE_HEADER):
        value = carrier.get(key)
        if isinstance(value, str) and value.strip():
            result[key] = value.strip()
    return result


def current_trace_carrier() -> dict[str, str]:
    """Return W3C carrier for the current active OpenTelemetry context."""
    try:
        from opentelemetry.propagate import inject

        carrier: dict[str, str] = {}
        inject(carrier)
        result: dict[str, str] = {}
        for key in (TRACEPARENT_HEADER, TRACESTATE_HEADER):
            value = carrier.get(key)
            if isinstance(value, str) and value.strip():
                result[key] = value.strip()
        return result
    except Exception:
        return {}


def inject_trace_context(
    carrier: dict[str, Any] | None = None,
) -> dict[str, str]:
    result = carrier_from_mapping(carrier)
    result.update(current_trace_carrier())
    return result


def extract_remote_context(carrier: dict[str, Any] | None):
    """Return an OpenTelemetry Context for a valid W3C carrier, or None."""
    normalized = carrier_from_mapping(carrier)
    if parse_traceparent(normalized.get(TRACEPARENT_HEADER)) is None:
        return None
    try:
        from opentelemetry import trace as trace_api
        from opentelemetry.propagate import extract

        context = extract(normalized)
        span_context = trace_api.get_current_span(context).get_span_context()
        if not span_context.is_valid:
            return None
        return context
    except Exception:
        return None


@contextmanager
def attached_carrier_context(
    carrier: dict[str, Any] | None,
) -> Iterator[object | None]:
    """Attach extracted remote trace context for the duration of a block."""
    context = extract_remote_context(carrier)
    if context is None:
        yield None
        return
    token = None
    try:
        from opentelemetry.context import attach, detach

        token = attach(context)
        yield context
    finally:
        if token is not None:
            try:
                from opentelemetry.context import detach

                detach(token)
            except Exception:
                pass


__all__ = [
    "TRACEPARENT_HEADER",
    "TRACESTATE_HEADER",
    "TraceParent",
    "attached_carrier_context",
    "carrier_from_mapping",
    "carrier_from_rq_kwargs",
    "carrier_from_sqs_attributes",
    "carrier_from_sqs_message",
    "current_trace_carrier",
    "extract_remote_context",
    "format_traceparent",
    "generate_traceparent",
    "inject_trace_context",
    "is_valid_span_id",
    "is_valid_trace_id",
    "parse_traceparent",
    "rq_trace_kwargs",
    "sqs_attributes_from_carrier",
    "trace_id_from_carrier",
]
