from __future__ import annotations

from contextlib import contextmanager
from typing import Any, Iterator

from app.config import settings
from observability.logging import get_logger

log = get_logger(stage="tracing")

_CONFIGURED = False
_MEMORY = None
_PROVIDER = None


def _build_exporter():
    exporter_name = (settings.otel_exporter or "memory").strip().lower()
    if exporter_name == "console":
        from opentelemetry.sdk.trace.export import ConsoleSpanExporter

        return ConsoleSpanExporter(), "simple"
    if exporter_name == "otlp":
        if not settings.otel_endpoint:
            log.warning("OTEL_ENDPOINT is not configured; using memory exporter")
        else:
            try:
                from opentelemetry.exporter.otlp.proto.http.trace_exporter import (
                    OTLPSpanExporter,
                )

                return OTLPSpanExporter(endpoint=settings.otel_endpoint), "batch"
            except Exception:
                log.exception(
                    "OTLP HTTP exporter could not be initialized; using memory exporter"
                )
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import (
        InMemorySpanExporter,
    )

    global _MEMORY
    _MEMORY = InMemorySpanExporter()
    return _MEMORY, "simple"


def configure_tracing(service_name: str | None = None) -> bool:
    global _CONFIGURED, _PROVIDER
    if _CONFIGURED:
        return True
    if not settings.otel_enabled:
        return False
    selected_service = service_name or settings.otel_service_name or settings.service_name
    try:
        from opentelemetry import trace
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import (
            BatchSpanProcessor,
            SimpleSpanProcessor,
        )
        from opentelemetry.sdk.trace.sampling import (
            ParentBased,
            TraceIdRatioBased,
        )

        ratio = max(0.0, min(1.0, float(settings.otel_trace_sample_ratio)))
        resource = Resource.create(
            {
                "service.name": selected_service,
                "service.namespace": "opsflow",
                "service.version": settings.app_version,
                "deployment.environment": settings.environment,
            }
        )
        provider = TracerProvider(
            resource=resource,
            sampler=ParentBased(TraceIdRatioBased(ratio)),
        )
        exporter, mode = _build_exporter()
        if exporter is not None:
            if mode == "batch":
                provider.add_span_processor(BatchSpanProcessor(exporter))
            else:
                provider.add_span_processor(SimpleSpanProcessor(exporter))
        trace.set_tracer_provider(provider)
        _PROVIDER = provider
        _CONFIGURED = True
        return True
    except Exception:
        log.exception("failed to configure OpenTelemetry tracing")
        _CONFIGURED = False
        _PROVIDER = None
        return False


def is_tracing_enabled() -> bool:
    return _CONFIGURED


def get_recorded_spans() -> list:
    if _MEMORY is None:
        return []
    return list(_MEMORY.get_finished_spans())


def force_flush_tracing(timeout_millis: int = 5000) -> bool:
    if _PROVIDER is None:
        return False
    try:
        return bool(_PROVIDER.force_flush(timeout_millis=timeout_millis))
    except Exception:
        log.exception("failed to flush OpenTelemetry spans")
        return False


def shutdown_tracing() -> None:
    global _CONFIGURED, _PROVIDER
    if _PROVIDER is None:
        return
    try:
        _PROVIDER.shutdown()
    except Exception:
        log.exception("failed to shut down OpenTelemetry tracing")
    finally:
        _PROVIDER = None
        _CONFIGURED = False


def _normalize_attribute(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value
    if isinstance(value, str):
        return value[:1024]
    if isinstance(value, (list, tuple)):
        normalized: list[Any] = []
        for item in value[:50]:
            if isinstance(item, (bool, int, float)):
                normalized.append(item)
            elif item is not None:
                normalized.append(str(item)[:256])
        return normalized
    return str(value)[:1024]


def set_span_attributes(active: Any, attributes: dict[str, Any] | None) -> None:
    if active is None or not isinstance(attributes, dict):
        return
    for key, value in attributes.items():
        normalized = _normalize_attribute(value)
        if normalized is None:
            continue
        try:
            active.set_attribute(str(key), normalized)
        except Exception:
            pass


def record_span_error(exc: BaseException, *, status_description: str | None = None) -> None:
    if not _CONFIGURED:
        return
    try:
        from opentelemetry import trace
        from opentelemetry.trace import Status, StatusCode

        active = trace.get_current_span()
        if active is None or not active.is_recording():
            return
        active.record_exception(exc)
        active.set_status(
            Status(
                StatusCode.ERROR,
                description=(status_description or str(exc))[:500],
            )
        )
    except Exception:
        pass


def get_current_trace_id() -> str | None:
    if not _CONFIGURED:
        return None
    try:
        from opentelemetry import trace

        span_context = trace.get_current_span().get_span_context()
        if not span_context.is_valid:
            return None
        return f"{span_context.trace_id:032x}"
    except Exception:
        return None


def get_current_span_id() -> str | None:
    if not _CONFIGURED:
        return None
    try:
        from opentelemetry import trace

        span_context = trace.get_current_span().get_span_context()
        if not span_context.is_valid:
            return None
        return f"{span_context.span_id:016x}"
    except Exception:
        return None


def get_active_traceparent() -> str | None:
    if not _CONFIGURED:
        return None
    try:
        from opentelemetry import trace

        span_context = trace.get_current_span().get_span_context()
        if not span_context.is_valid:
            return None
        from observability.trace_context import format_traceparent

        return format_traceparent(
            trace_id=f"{span_context.trace_id:032x}",
            span_id=f"{span_context.span_id:016x}",
            trace_flags=int(span_context.trace_flags),
        )
    except Exception:
        return None


def _resolve_kind(kind: Any) -> Any:
    if kind is None:
        return None
    if not isinstance(kind, str):
        return kind
    try:
        from opentelemetry.trace import SpanKind

        return {
            "internal": SpanKind.INTERNAL,
            "server": SpanKind.SERVER,
            "client": SpanKind.CLIENT,
            "producer": SpanKind.PRODUCER,
            "consumer": SpanKind.CONSUMER,
        }.get(kind.strip().lower())
    except Exception:
        return None


@contextmanager
def span(
    name: str,
    *,
    kind: Any = None,
    attributes: dict[str, Any] | None = None,
    **extra_attributes: Any,
) -> Iterator[Any]:
    if not _CONFIGURED:
        yield None
        return
    from opentelemetry import trace

    tracer = trace.get_tracer("opsflow")
    with tracer.start_as_current_span(name, kind=_resolve_kind(kind)) as active:
        set_span_attributes(active, attributes)
        set_span_attributes(active, extra_attributes)
        yield active


__all__ = [
    "configure_tracing",
    "force_flush_tracing",
    "get_active_traceparent",
    "get_current_span_id",
    "get_current_trace_id",
    "get_recorded_spans",
    "is_tracing_enabled",
    "record_span_error",
    "set_span_attributes",
    "shutdown_tracing",
    "span",
]
