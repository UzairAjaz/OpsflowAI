from __future__ import annotations

import argparse
import json
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select

from app.agents.health.service import (
    active_scan_for_mapping,
    create_health_scan,
    run_health_scan,
)
from app.agents.runtime.kill_switch import (
    health_auto_scan_enabled,
    health_platform_kill_switch_active,
)
from app.config import settings
from db.models import HealthScan, RepositoryMapping
from db.session import SessionLocal
from db.tenant_context import get_tenant_context, set_tenant_context
from observability.logging import configure_logging, get_logger
from observability.tracing import configure_tracing, force_flush_tracing

log = get_logger(stage="agents.health.worker")


def _enabled_mapping_refs() -> list[tuple[str, uuid.UUID]]:
    previous = get_tenant_context()
    set_tenant_context(None, platform_admin=True)
    try:
        with SessionLocal() as session:
            rows = session.execute(
                select(
                    RepositoryMapping.tenant_id,
                    RepositoryMapping.mapping_id,
                )
                .where(
                    RepositoryMapping.enabled.is_(True),
                    RepositoryMapping.health_scan_enabled.is_(True),
                )
                .order_by(
                    RepositoryMapping.tenant_id,
                    RepositoryMapping.mapping_id,
                )
            ).all()
            return [(row[0], row[1]) for row in rows]
    finally:
        set_tenant_context(previous[0], platform_admin=previous[1])


def _mark_enqueue_failed(scan_id: uuid.UUID, tenant_id: str, error: str) -> None:
    set_tenant_context(tenant_id)
    with SessionLocal() as session:
        scan = session.get(HealthScan, scan_id)
        if scan is None:
            return
        scan.status = "failed"
        scan.error = f"enqueue failed: {error}"[:4000]
        scan.finished_at = datetime.now(timezone.utc)
        session.commit()


def run_scheduled_scans(
    *,
    now: datetime | None = None,
    inline: bool = False,
    enqueue_func: Any | None = None,
) -> list[dict[str, Any]]:
    """Create and dispatch scans for projects whose health schedule is due."""
    if health_platform_kill_switch_active():
        log.info("scheduled health scans skipped; platform kill switch is active")
        return []
    current = now or datetime.now(timezone.utc)
    results: list[dict[str, Any]] = []
    for tenant_id, mapping_id in _enabled_mapping_refs():
        try:
            set_tenant_context(tenant_id)
            with SessionLocal() as session:
                mapping = session.get(RepositoryMapping, mapping_id)
                if mapping is None or not health_auto_scan_enabled(mapping):
                    continue
                if active_scan_for_mapping(session, mapping.mapping_id) is not None:
                    continue
                interval_minutes = max(
                    1,
                    int(
                        mapping.health_scan_interval_minutes
                        or settings.health_scan_interval_minutes
                    ),
                )
                last_scan = mapping.last_health_scan_at
                if last_scan is not None:
                    last_aware = last_scan
                    if last_aware.tzinfo is None:
                        last_aware = last_aware.replace(tzinfo=timezone.utc)
                    if current - last_aware < timedelta(minutes=interval_minutes):
                        continue
                scan = create_health_scan(
                    session,
                    mapping,
                    trigger="scheduled",
                    requested_by="scheduler",
                    requested_agents=None,
                    use_llm=bool(settings.health_llm_enabled),
                )
                scan_id = scan.scan_id

            if inline:
                result = run_health_scan(scan_id, tenant_id=tenant_id)
                results.append(result)
            else:
                enqueue = enqueue_func
                if enqueue is None:
                    from worker.queue import enqueue_health_scan

                    enqueue = enqueue_health_scan
                try:
                    job = enqueue(str(scan_id), tenant_id)
                    results.append(
                        {
                            "status": "queued",
                            "scan_id": str(scan_id),
                            "tenant_id": tenant_id,
                            "job_id": getattr(job, "id", None),
                        }
                    )
                except Exception as exc:
                    log.bind(
                        scan_id=str(scan_id),
                        tenant_id=tenant_id,
                        error=str(exc),
                    ).exception("failed to enqueue scheduled health scan")
                    _mark_enqueue_failed(scan_id, tenant_id, str(exc))
                    results.append(
                        {
                            "status": "enqueue_failed",
                            "scan_id": str(scan_id),
                            "tenant_id": tenant_id,
                            "error": str(exc)[:500],
                        }
                    )
        except Exception as exc:
            log.bind(
                tenant_id=tenant_id,
                mapping_id=str(mapping_id),
                error=str(exc),
            ).exception("scheduled health scan creation failed")
            results.append(
                {
                    "status": "failed",
                    "mapping_id": str(mapping_id),
                    "tenant_id": tenant_id,
                    "error": str(exc)[:500],
                }
            )
    return results


def _run_rq_worker(burst: bool) -> None:
    from rq import SimpleWorker

    from worker.queue import get_connection, get_health_queue

    while True:
        if health_platform_kill_switch_active():
            log.info("health RQ worker paused; platform kill switch is active")
            if burst:
                return
            time.sleep(5)
            continue
        worker = SimpleWorker([get_health_queue()], connection=get_connection())
        worker.work(burst=burst)
        return


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run scheduled OpsFlow repository health scans"
    )
    parser.add_argument("--once", action="store_true", help="Run one scheduler pass")
    parser.add_argument(
        "--inline",
        action="store_true",
        help="Execute due scans inline instead of enqueueing RQ jobs",
    )
    parser.add_argument("--scan-id", help="Execute a single scan id inline")
    parser.add_argument("--tenant-id", help="Tenant id for --scan-id")
    parser.add_argument(
        "--rq",
        action="store_true",
        help="Run an RQ worker on the health queue",
    )
    parser.add_argument("--burst", action="store_true", help="Burst mode for --rq")
    args = parser.parse_args()

    configure_logging(settings.log_level)
    configure_tracing()
    try:
        if args.rq:
            _run_rq_worker(args.burst)
            return
        if args.scan_id:
            scan_uuid = uuid.UUID(args.scan_id)
            tenant_id = args.tenant_id
            if not tenant_id:
                previous = get_tenant_context()
                set_tenant_context(None, platform_admin=True)
                try:
                    with SessionLocal() as session:
                        row = session.get(HealthScan, scan_uuid)
                        tenant_id = row.tenant_id if row is not None else None
                finally:
                    set_tenant_context(previous[0], platform_admin=previous[1])
            if not tenant_id:
                raise SystemExit(f"Scan not found: {scan_uuid}")
            result = run_health_scan(scan_uuid, tenant_id=tenant_id)
            print(json.dumps(result, indent=2, default=str))
            return
        if args.once:
            results = run_scheduled_scans(inline=args.inline)
            print(json.dumps(results, indent=2, default=str))
            return
        while True:
            if health_platform_kill_switch_active():
                log.info("health scheduler paused; platform kill switch is active")
            else:
                try:
                    run_scheduled_scans(inline=args.inline)
                except Exception:
                    log.exception("health scheduler pass failed; will retry")
            time.sleep(max(1, settings.health_scheduler_poll_seconds))
    except KeyboardInterrupt:
        return
    finally:
        force_flush_tracing()


if __name__ == "__main__":
    main()
