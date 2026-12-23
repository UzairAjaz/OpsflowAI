from __future__ import annotations

import uuid
from datetime import datetime, timezone

from app.code_fix.kill_switch import platform_kill_switch_active
from db.models import Incident, ProcessedAlert
from db.session import SessionLocal
from db.tenant_context import set_tenant_context
from observability.logging import get_logger
from observability.trace_context import (
    attached_carrier_context,
    carrier_from_rq_kwargs,
)
from observability.tracing import (
    get_current_trace_id,
    set_span_attributes,
    span,
)
from worker.graph_runner import run_incident

def create_incident(
    alert_signature: str, *, tenant_id: str | None = None
) -> tuple[str, bool]:

    with SessionLocal() as session:
        row = session.get(ProcessedAlert, alert_signature)
        if row is None:
            return "", False
        if tenant_id and row.tenant_id != tenant_id:
            return "", False
        if row.incident_id is not None:
            return str(row.incident_id), False

        incident = Incident(
            thread_id=f"inc-{uuid.uuid4().hex[:8]}",
            source=row.source,
            service=row.service,
            tenant_id=row.tenant_id,
            error_class=row.error_class or "unknown",
            severity=row.severity,
            status="pending",
            trace_id=get_current_trace_id() or None,
        )
        session.add(incident)
        session.flush()
        row.incident_id = incident.incident_id
        session.commit()
        return str(incident.incident_id), True

def handle_new_alert(
    alert_signature: str,
    payload: dict,
    graph=None,
    tenant_id: str | None = None,
    traceparent: str | None = None,
    tracestate: str | None = None,
) -> dict:
    carrier = carrier_from_rq_kwargs(
        {"traceparent": traceparent, "tracestate": tracestate}
    )
    with attached_carrier_context(carrier):
        with span(
            "rq.alert.process",
            kind="consumer",
            attributes={
                "alert.signature": str(alert_signature)[:64],
                "tenant_id": tenant_id or "",
            },
        ) as active:
            result = _handle_new_alert_impl(
                alert_signature,
                payload,
                graph=graph,
                tenant_id=tenant_id,
            )
            set_span_attributes(
                active,
                {
                    "worker.status": str(result.get("status", "")),
                    "incident_id": str(result.get("incident_id", "")),
                },
            )
            return result


def _handle_new_alert_impl(
    alert_signature: str,
    payload: dict,
    graph=None,
    tenant_id: str | None = None,
) -> dict:
    if platform_kill_switch_active():
        get_logger(stage="worker").info(
            "new alert job skipped; platform kill switch is active"
        )
        return {"status": "paused", "incident_id": ""}
    resolved_tenant = (tenant_id or "").strip() or None
    if resolved_tenant is None:
        # Resolve the trusted tenant from the already-ingested alert row, not
        # from the untrusted job payload.
        set_tenant_context(None, platform_admin=True)
        with SessionLocal() as lookup_session:
            alert_row = lookup_session.get(ProcessedAlert, alert_signature)
            resolved_tenant = alert_row.tenant_id if alert_row is not None else None
        if not resolved_tenant:
            # Never leak platform-admin context into the next job on this thread.
            set_tenant_context(None)
    if not resolved_tenant:
        return {"status": "skipped", "incident_id": ""}
    set_tenant_context(resolved_tenant)
    incident_id, created = create_incident(
        alert_signature, tenant_id=resolved_tenant
    )
    if not created:
        get_logger(stage="worker", incident_id=incident_id).info(
            "incident already exists; skipping"
        )
        return {"status": "skipped", "incident_id": incident_id}

    with SessionLocal() as session:
        incident = session.get(Incident, uuid.UUID(incident_id))
        thread_id = incident.thread_id
        tenant_id = incident.tenant_id
        service = incident.service
        error_class = incident.error_class or ""

    error_log = str(payload.get("raw_log") or "")
    result = run_incident(
        thread_id=thread_id,
        error_log=error_log,
        tenant_id=tenant_id,
        service=service,
        error_class=error_class,
        graph=graph,
    )

    paused = isinstance(result, dict) and "__interrupt__" in result
    graph_status = result.get("status", "processed") if isinstance(result, dict) else "processed"

    with SessionLocal() as session:
        incident = session.get(Incident, uuid.UUID(incident_id))
        if paused:
            incident.status = "awaiting_approval"
            incident.approval_requested_at = datetime.now(timezone.utc)
        else:
            incident.status = graph_status
        session.commit()

    if paused:
        summary = result["__interrupt__"][0].value
        from integrations.notifications import dispatch_approval

        results = dispatch_approval(summary)
        delivery = ", ".join(
            f"{result.channel}={'ok' if result.ok else 'failed'}"
            + (f" ({result.detail})" if result.detail and not result.ok else "")
            for result in results
        )
        get_logger(stage="worker", incident_id=incident_id).info(
            f"approval requested; notifications: {delivery}"
        )
    elif graph_status == "escalated":
        get_logger(stage="worker", incident_id=incident_id).warning(
            "incident escalated before approval; no approval notification sent"
        )

    get_logger(stage="worker", incident_id=incident_id, status=graph_status).info(
        "incident processed"
    )
    return {
        "status": "awaiting_approval" if paused else "processed",
        "incident_id": incident_id,
        "graph_status": graph_status,
    }


def run_memory_ingest_job(
    tenant_id: str,
    source_type: str,
    source_id: str,
    traceparent: str | None = None,
    tracestate: str | None = None,
) -> dict:
    """RQ entry point for institutional memory ingestion."""
    from app.agents.runtime.memory import (
        ingest_memory_event,
        memory_platform_kill_switch_active,
    )

    if memory_platform_kill_switch_active():
        return {
            "status": "platform_kill_switch",
            "tenant_id": tenant_id,
            "source_type": source_type,
            "source_id": source_id,
        }
    carrier = carrier_from_rq_kwargs(
        {"traceparent": traceparent, "tracestate": tracestate}
    )
    with attached_carrier_context(carrier):
        with span(
            "rq.memory_ingest",
            kind="consumer",
            attributes={
                "tenant_id": tenant_id,
                "memory.source_type": source_type,
                "memory.source_id": source_id,
            },
        ) as active:
            result = ingest_memory_event(tenant_id, source_type, source_id)
            set_span_attributes(
                active,
                {"worker.status": str(result.get("status", ""))},
            )
            return result


def run_health_scan_job(
    scan_id: str,
    tenant_id: str | None = None,
    traceparent: str | None = None,
    tracestate: str | None = None,
) -> dict:
    """RQ entry point for a proactive repository health scan."""
    from app.agents.runtime.kill_switch import health_platform_kill_switch_active

    if platform_kill_switch_active() or health_platform_kill_switch_active():
        return {
            "status": "platform_kill_switch",
            "scan_id": scan_id,
        }
    from app.agents.health.service import run_health_scan

    carrier = carrier_from_rq_kwargs(
        {"traceparent": traceparent, "tracestate": tracestate}
    )
    with attached_carrier_context(carrier):
        with span(
            "rq.health_scan",
            kind="consumer",
            attributes={
                "scan_id": scan_id,
                "tenant_id": tenant_id or "",
            },
        ) as active:
            result = run_health_scan(uuid.UUID(scan_id), tenant_id=tenant_id)
            set_span_attributes(
                active,
                {"worker.status": str(result.get("status", ""))},
            )
            return result


def run_code_fix_job(
    incident_id: str,
    tenant_id: str | None = None,
    traceparent: str | None = None,
    tracestate: str | None = None,
) -> dict:
    """RQ entry point for a UI-requested code-fix retry."""
    if platform_kill_switch_active():
        return {
            "status": "platform_kill_switch",
            "incident_id": incident_id,
        }
    from app.code_fix.runner import run_code_fix

    carrier = carrier_from_rq_kwargs(
        {"traceparent": traceparent, "tracestate": tracestate}
    )
    with attached_carrier_context(carrier):
        with span(
            "rq.code_fix",
            kind="consumer",
            attributes={
                "incident_id": incident_id,
                "tenant_id": tenant_id or "",
            },
        ) as active:
            result = run_code_fix(uuid.UUID(incident_id), tenant_id=tenant_id)
            set_span_attributes(
                active,
                {"worker.status": str(result.get("status", ""))},
            )
            return result
