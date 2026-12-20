from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import or_, update

from db.models import Incident
from db.session import SessionLocal
from db.tenant_context import get_tenant_context, set_tenant_context
from observability.logging import get_logger

log = get_logger(stage="worker.lock")

# A crashed worker must not hold an incident forever. Locks older than this are
# treated as stale and may be claimed by another worker.
PROCESSING_LOCK_STALE_SECONDS = 600


def stale_lock_cutoff(now: datetime | None = None) -> datetime:
    current = now or datetime.now(timezone.utc)
    return current - timedelta(seconds=PROCESSING_LOCK_STALE_SECONDS)


def _platform_context():
    previous = get_tenant_context()
    set_tenant_context(None, platform_admin=True)
    return previous


def _restore_context(previous) -> None:
    tenant_id, platform_admin = previous
    set_tenant_context(tenant_id, platform_admin=platform_admin)


def claim_incident(
    incident_id: uuid.UUID,
    *,
    now: datetime | None = None,
    stale_after_seconds: int = PROCESSING_LOCK_STALE_SECONDS,
) -> bool:
    """Atomically claim an incident for processing.

    Uses a single conditional UPDATE so concurrent workers cannot both win the
    claim. A lock older than ``stale_after_seconds`` is considered stale and can
    be recovered.
    """
    current = now or datetime.now(timezone.utc)
    cutoff = current - timedelta(seconds=stale_after_seconds)
    previous = _platform_context()
    try:
        with SessionLocal() as session:
            result = session.execute(
                update(Incident)
                .where(
                    Incident.incident_id == incident_id,
                    or_(
                        Incident.processing_lock.is_(False),
                        Incident.processing_lock_at.is_(None),
                        Incident.processing_lock_at < cutoff,
                    ),
                )
                .values(
                    processing_lock=True,
                    processing_lock_at=current,
                )
                .execution_options(synchronize_session=False)
            )
            session.commit()
            return bool(result.rowcount)
    except Exception:
        log.bind(incident_id=str(incident_id)).exception(
            "failed to claim incident processing lock"
        )
        return False
    finally:
        _restore_context(previous)


def release_incident(incident_id: uuid.UUID) -> None:
    """Release an incident processing lock, ignoring already-released rows."""
    previous = _platform_context()
    try:
        with SessionLocal() as session:
            session.execute(
                update(Incident)
                .where(Incident.incident_id == incident_id)
                .values(
                    processing_lock=False,
                    processing_lock_at=None,
                )
                .execution_options(synchronize_session=False)
            )
            session.commit()
    except Exception:
        log.bind(incident_id=str(incident_id)).exception(
            "failed to release incident processing lock"
        )
    finally:
        _restore_context(previous)


def incident_exists(incident_id: uuid.UUID) -> bool:
    previous = _platform_context()
    try:
        with SessionLocal() as session:
            return session.get(Incident, incident_id) is not None
    finally:
        _restore_context(previous)


def is_incident_claimable(
    incident: Incident, *, now: datetime | None = None
) -> bool:
    if not incident.processing_lock:
        return True
    if incident.processing_lock_at is None:
        return True
    return incident.processing_lock_at < stale_lock_cutoff(now)


__all__ = [
    "PROCESSING_LOCK_STALE_SECONDS",
    "claim_incident",
    "incident_exists",
    "is_incident_claimable",
    "release_incident",
    "stale_lock_cutoff",
]
