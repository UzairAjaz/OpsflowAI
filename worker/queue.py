from __future__ import annotations

from redis import Redis
from rq import Queue

from app.config import settings
from observability.trace_context import current_trace_carrier, rq_trace_kwargs

QUEUE_NAME = settings.queue_name
_CONNECTION: Redis | None = None

def get_connection() -> Redis:
    global _CONNECTION
    if _CONNECTION is None:
        _CONNECTION = Redis.from_url(settings.redis_url)
    return _CONNECTION

def get_queue() -> Queue:
    return Queue(QUEUE_NAME, connection=get_connection())


def get_health_queue() -> Queue:
    return Queue(settings.health_queue_name, connection=get_connection())


def get_memory_queue() -> Queue:
    return Queue(settings.memory_queue_name, connection=get_connection())

def enqueue_incident(
    alert_signature: str, payload: dict, tenant_id: str | None = None
):
    from worker.tasks import handle_new_alert

    job_id = f"incident_{alert_signature}"
    extra_kwargs = {"tenant_id": tenant_id} if tenant_id is not None else {}
    extra_kwargs.update(rq_trace_kwargs(current_trace_carrier()))
    return get_queue().enqueue(
        handle_new_alert,
        alert_signature,
        payload,
        job_id=job_id,
        job_timeout=settings.worker_job_timeout_seconds,
        result_ttl=settings.queue_result_ttl_seconds,
        failure_ttl=settings.queue_failure_ttl_seconds,
        **extra_kwargs,
    )


def enqueue_code_fix(incident_id: str, tenant_id: str | None = None):
    from worker.tasks import run_code_fix_job

    return get_queue().enqueue(
        run_code_fix_job,
        incident_id,
        tenant_id,
        job_id=f"code_fix_{incident_id}",
        job_timeout=settings.worker_job_timeout_seconds,
        result_ttl=settings.queue_result_ttl_seconds,
        failure_ttl=settings.queue_failure_ttl_seconds,
        **rq_trace_kwargs(current_trace_carrier()),
    )


def enqueue_health_scan(scan_id: str, tenant_id: str | None = None):
    from worker.tasks import run_health_scan_job

    return get_health_queue().enqueue(
        run_health_scan_job,
        scan_id,
        tenant_id,
        job_id=f"health_scan_{scan_id}",
        job_timeout=settings.worker_job_timeout_seconds,
        result_ttl=settings.queue_result_ttl_seconds,
        failure_ttl=settings.queue_failure_ttl_seconds,
        **rq_trace_kwargs(current_trace_carrier()),
    )


def enqueue_memory_ingest(
    tenant_id: str,
    source_type: str,
    source_id: str,
):
    from worker.tasks import run_memory_ingest_job

    job_id = f"memory_{source_type}_{tenant_id}_{source_id}"
    return get_memory_queue().enqueue(
        run_memory_ingest_job,
        tenant_id,
        source_type,
        source_id,
        job_id=job_id[:255],
        job_timeout=settings.worker_job_timeout_seconds,
        result_ttl=settings.queue_result_ttl_seconds,
        failure_ttl=settings.queue_failure_ttl_seconds,
        **rq_trace_kwargs(current_trace_carrier()),
    )
