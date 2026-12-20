from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import and_, or_, update

from app.config import settings
from db.models import HealthScan
from db.session import SessionLocal
from db.tenant_context import get_tenant_context, set_tenant_context
from observability.logging import get_logger

log = get_logger(stage="agents.lock")


def _platform_context():
    previous = get_tenant_context()
    set_tenant_context(None, platform_admin=True)
    return previous


def _restore_context(previous) -> None:
    tenant_id, platform_admin = previous
    set_tenant_context(tenant_id, platform_admin=platform_admin)


def claim_scan(
    scan_id: uuid.UUID,
    *,
    now: datetime | None = None,
    stale_after_seconds: int | None = None,
) -> bool:
    """Atomically claim a queued/stale-health scan for processing."""
    current = now or datetime.now(timezone.utc)
    stale = int(stale_after_seconds or settings.health_scan_lock_stale_seconds)
    cutoff = current - timedelta(seconds=stale)
    previous = _platform_context()
    try:
        with SessionLocal() as session:
            result = session.execute(
                update(HealthScan)
                .where(
                    HealthScan.scan_id == scan_id,
                    or_(
                        HealthScan.status == "queued",
                        and_(
                            HealthScan.status == "running",
                            or_(
                                HealthScan.processing_lock.is_(False),
                                HealthScan.processing_lock_at.is_(None),
                                HealthScan.processing_lock_at < cutoff,
                            ),
                        ),
                    ),
                )
                .values(
                    processing_lock=True,
                    processing_lock_at=current,
                    status="running",
                    started_at=current,
                )
                .execution_options(synchronize_session=False)
            )
            session.commit()
            return bool(result.rowcount)
    except Exception:
        log.bind(scan_id=str(scan_id)).exception("failed to claim health scan lock")
        return False
    finally:
        _restore_context(previous)


def release_scan(scan_id: uuid.UUID) -> None:
    previous = _platform_context()
    try:
        with SessionLocal() as session:
            session.execute(
                update(HealthScan)
                .where(HealthScan.scan_id == scan_id)
                .values(processing_lock=False, processing_lock_at=None)
                .execution_options(synchronize_session=False)
            )
            session.commit()
    except Exception:
        log.bind(scan_id=str(scan_id)).exception("failed to release health scan lock")
    finally:
        _restore_context(previous)


def scan_exists(scan_id: uuid.UUID) -> bool:
    previous = _platform_context()
    try:
        with SessionLocal() as session:
            return session.get(HealthScan, scan_id) is not None
    finally:
        _restore_context(previous)


__all__ = ["claim_scan", "release_scan", "scan_exists"]
