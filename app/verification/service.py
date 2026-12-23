from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from botocore.exceptions import (
    BotoCoreError,
    ClientError,
    NoCredentialsError,
    PartialCredentialsError,
)
from sqlalchemy import or_, select

from api.services.credentials import CredentialError, aws_session_for_project
from app.agents.runtime.memory import schedule_incident_memory
from app.code_fix.kill_switch import platform_kill_switch_active
from app.config import settings
from app.revert.service import create_revert_pr
from db.models import AuditLog, Incident, RepositoryMapping, Tenant
from db.session import SessionLocal
from db.tenant_context import set_tenant_context
from ingestion.code_alerts import normalize_repo_path
from integrations.github_app import GitHubAppClient
from integrations.notifications import send_gmail_event
from observability.logging import get_logger
from observability.tracing import set_span_attributes, span
from worker.incident_lock import (
    claim_incident,
    incident_exists,
    release_incident,
    stale_lock_cutoff,
)

log = get_logger(stage="verification")

_CREDENTIAL_ERROR_CODES = {
    "AccessDenied",
    "AccessDeniedException",
    "AuthFailure",
    "ExpiredToken",
    "ExpiredTokenException",
    "InvalidClientTokenId",
    "InvalidIdentityToken",
    "SignatureDoesNotMatch",
    "UnrecognizedClientException",
}


class VerificationCredentialsError(RuntimeError):
    """Raised when tenant/project AWS credentials are missing or invalid."""


class VerificationFormatError(RuntimeError):
    """Raised when logs cannot be safely mapped to the expected fingerprint."""


def _parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _fingerprint(record: dict) -> str:
    return "|".join(
        [
            str(record.get("service") or ""),
            str(record.get("error_class") or record.get("exception_type") or ""),
            str(record.get("file") or record.get("file_path") or ""),
            str(record.get("line") or record.get("line_number") or 0),
        ]
    )


def _format_error_record(raw: str) -> dict:
    return {
        "__verification_format_error__": True,
        "__raw__": str(raw or "")[:1000],
    }


def _expected_fingerprint(
    incident: Incident, mapping: RepositoryMapping
) -> str | None:
    service = (incident.service or "").strip()
    error_class = (incident.error_class or "").strip()
    file_path = (incident.file_path or "").replace("\\", "/").lstrip("/")
    line_number = incident.line_number
    if service and error_class and file_path and line_number is not None:
        return f"{service}|{error_class}|{file_path}|{int(line_number)}"

    parts = (incident.error_fingerprint or "").split("|")
    if len(parts) < 4:
        return None
    stored_service = parts[0].strip() or service
    stored_class = parts[1].strip() or error_class
    stored_file = "|".join(parts[2:-1]).strip()
    try:
        stored_line = int(parts[-1].strip())
    except (TypeError, ValueError):
        return None
    if not stored_service or not stored_class or not stored_file:
        return None
    normalized = normalize_repo_path(
        stored_file,
        mapping.local_repo_root,
        mapping.repo_path or "",
    )
    if not normalized:
        return None
    return f"{stored_service}|{stored_class}|{normalized}|{stored_line}"


def _record_fingerprint(
    record: dict, mapping: RepositoryMapping
) -> str | None:
    if record.get("__verification_format_error__"):
        return None
    service = str(record.get("service") or mapping.service or "").strip()
    error_class = str(
        record.get("error_class")
        or record.get("exception_type")
        or record.get("error")
        or ""
    ).strip()
    raw_file = str(
        record.get("file") or record.get("file_path") or ""
    ).strip()
    raw_line = record.get("line", record.get("line_number"))
    if not service or not error_class or not raw_file or raw_line in (None, ""):
        return None
    try:
        line_number = int(raw_line)
    except (TypeError, ValueError):
        return None
    normalized_file = normalize_repo_path(
        raw_file,
        mapping.local_repo_root,
        mapping.repo_path or "",
    )
    if not normalized_file:
        return None
    return f"{service}|{error_class}|{normalized_file}|{line_number}"


def _cloudwatch_errors(
    start: datetime,
    *,
    log_group: str,
    aws_session,
) -> list[dict]:
    if aws_session is None:
        raise VerificationCredentialsError(
            "No tenant AWS credentials are configured for this project"
        )
    try:
        client = aws_session.client("logs")
        start_ms = int(start.timestamp() * 1000)
        events: list[dict] = []
        token: str | None = None
        while True:
            kwargs = {
                "logGroupName": log_group,
                "startTime": start_ms,
                "filterPattern": settings.verification_filter_pattern,
                "limit": 1000,
            }
            if token:
                kwargs["nextToken"] = token
            response = client.filter_log_events(**kwargs)
            for item in response.get("events", []):
                raw_message = item.get("message", "")
                try:
                    record = json.loads(raw_message)
                except (TypeError, json.JSONDecodeError):
                    events.append(_format_error_record(raw_message))
                    continue
                if isinstance(record, dict):
                    events.append(record)
                else:
                    events.append(_format_error_record(raw_message))
            token = response.get("nextToken")
            if not token:
                break
        return events
    except (NoCredentialsError, PartialCredentialsError) as exc:
        raise VerificationCredentialsError(
            "Tenant AWS credentials are missing or invalid"
        ) from exc
    except ClientError as exc:
        code = str(exc.response.get("Error", {}).get("Code") or "")
        if code in _CREDENTIAL_ERROR_CODES:
            raise VerificationCredentialsError(
                f"Tenant AWS credentials were rejected by CloudWatch ({code})"
            ) from exc
        raise
    except BotoCoreError as exc:
        raise VerificationCredentialsError(
            f"Tenant AWS credentials could not be used: {exc}"
        ) from exc


def _file_errors(start: datetime) -> list[dict]:
    path = Path(settings.verification_log_file)
    if not path.is_file():
        return []
    events: list[dict] = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            events.append(_format_error_record(line))
            continue
        if not isinstance(record, dict):
            events.append(_format_error_record(line))
            continue
        timestamp = _parse_dt(record.get("timestamp"))
        if timestamp and timestamp < start:
            continue
        events.append(record)
    return events


def fetch_errors(
    start: datetime,
    *,
    incident: Incident,
    mapping: RepositoryMapping,
    db_session,
    aws_session=None,
) -> list[dict]:
    if settings.verification_log_source == "file":
        return _file_errors(start)

    # Strictly tenant/project scoped: never fall back to a global log group or
    # the platform AWS profile.
    log_group = incident.log_group or mapping.log_group
    if not log_group:
        raise VerificationFormatError(
            "No tenant log group is configured for this incident or project"
        )
    if aws_session is None:
        try:
            aws_session = aws_session_for_project(
                db_session,
                tenant_id=mapping.tenant_id,
                project_id=mapping.mapping_id,
            )
        except CredentialError as exc:
            raise VerificationCredentialsError(
                f"Tenant AWS credentials unavailable: {exc.detail}"
            ) from exc
    if aws_session is None:
        raise VerificationCredentialsError(
            "No tenant AWS credentials are configured for this project"
        )
    return _cloudwatch_errors(
        start,
        log_group=log_group,
        aws_session=aws_session,
    )


def _client(incident: Incident, mapping: RepositoryMapping) -> GitHubAppClient:
    return GitHubAppClient(
        app_id=settings.github_app_id,
        installation_id=(
            mapping.github_installation_id or settings.github_installation_id
        ),
        private_key_path=settings.github_app_private_key_path,
        repo=mapping.repo_full_name,
        api_url=settings.github_api_url,
    )


def _audit(session, incident: Incident, action: str, details: dict) -> None:
    if session.get(Tenant, incident.tenant_id) is None:
        return
    session.add(
        AuditLog(
            tenant_id=incident.tenant_id,
            incident_id=incident.incident_id,
            action=action,
            actor="system",
            details=details,
        )
    )


def _schedule_memory(incident: Incident, *, include_revert: bool = False) -> None:
    try:
        schedule_incident_memory(
            incident.incident_id,
            incident.tenant_id,
            include_verification=True,
            include_revert=include_revert,
        )
    except Exception:
        log.bind(incident_id=str(incident.incident_id)).warning(
            "failed to schedule memory ingestion after verification update"
        )


def _mark_missing_credentials(
    session, incident: Incident, error: str
) -> dict:
    incident.verification_status = "missing_credentials"
    incident.status = "missing_credentials"
    _audit(
        session,
        incident,
        "verification.missing_credentials",
        {"error": error[:1000]},
    )
    session.commit()
    _schedule_memory(incident)
    log.bind(
        incident_id=str(incident.incident_id),
        tenant_id=incident.tenant_id,
        boundary="verification_credentials",
        error=error,
    ).error("verification failed closed: tenant AWS credentials missing or invalid")
    return {
        "status": "missing_credentials",
        "incident_id": str(incident.incident_id),
        "error": error,
    }


def _mark_inconclusive(
    session,
    incident: Incident,
    *,
    reason: str,
    expected_fingerprint: str | None,
    observed_fingerprints: list[str],
) -> dict:
    incident.verification_status = "inconclusive"
    incident.status = "inconclusive"
    _audit(
        session,
        incident,
        "verification.inconclusive",
        {
            "reason": reason,
            "expected_fingerprint": expected_fingerprint or "",
            "observed_fingerprints": observed_fingerprints,
        },
    )
    session.commit()
    _schedule_memory(incident)
    log.bind(
        incident_id=str(incident.incident_id),
        tenant_id=incident.tenant_id,
        expected_fingerprint=expected_fingerprint or "",
        observed_fingerprints=observed_fingerprints,
        reason=reason,
    ).warning("verification inconclusive; incident not auto-resolved")
    return {
        "status": "inconclusive",
        "incident_id": str(incident.incident_id),
        "reason": reason,
    }


def _verify_incident_locked(
    incident_id: uuid.UUID, *, now: datetime | None = None
) -> dict:
    # The verification worker is a trusted platform process and must be able
    # to inspect incidents across tenants.
    set_tenant_context(None, platform_admin=True)
    now = now or datetime.now(timezone.utc)
    with SessionLocal() as session:
        incident = session.get(Incident, incident_id)
        if incident is None:
            return {"status": "incident_missing"}
        mapping = (
            session.get(RepositoryMapping, incident.repository_mapping_id)
            if incident.repository_mapping_id
            else None
        )
        if mapping is None:
            return {"status": "repo_mapping_missing"}
        if not incident.pr_number:
            return {"status": "no_pr"}

        # Scope subsequent reads/writes to the incident's workspace.
        set_tenant_context(incident.tenant_id)
        session.commit()

        # Fail closed on missing/invalid tenant credentials before making any
        # GitHub call or touching logs. File-log mode is an explicit local
        # test path and does not use AWS credentials.
        prefetched_aws_session = None
        if settings.verification_log_source != "file":
            try:
                prefetched_aws_session = aws_session_for_project(
                    session,
                    tenant_id=mapping.tenant_id,
                    project_id=mapping.mapping_id,
                )
            except CredentialError as exc:
                return _mark_missing_credentials(
                    session,
                    incident,
                    f"Tenant AWS credentials unavailable: {exc.detail}",
                )
            if prefetched_aws_session is None:
                return _mark_missing_credentials(
                    session,
                    incident,
                    "No tenant AWS credentials are configured for this project",
                )

        client = _client(incident, mapping)
        pr = client.get_pr(incident.pr_number)
        incident.pr_state = "merged" if pr.get("merged") else pr.get("state")

        if not pr.get("merged"):
            if pr.get("state") == "closed":
                incident.status = "rejected"
                session.commit()
                _schedule_memory(incident)
            return {"status": "not_merged"}

        merged_at = _parse_dt(pr.get("merged_at")) or now
        if incident.verification_status is None:
            incident.merged_at = merged_at
            incident.merge_commit_sha = pr.get("merge_commit_sha")
            incident.verification_started_at = merged_at
            incident.verification_deadline = merged_at + timedelta(
                minutes=settings.verification_window_minutes
            )
            incident.verification_status = "pending"
            incident.fix_status = "merged"
            incident.status = "verifying"
            _audit(
                session,
                incident,
                "verification.started",
                {
                    "pr_number": incident.pr_number,
                    "merge_commit_sha": incident.merge_commit_sha or "",
                },
            )
            session.commit()
            _schedule_memory(incident)
            log.bind(
                incident_id=str(incident.incident_id),
                pr_number=incident.pr_number,
            ).info("PR merged; verification window started")

        if incident.verification_status in {"verified", "resurfaced", "inconclusive"}:
            return {"status": incident.verification_status}

        start = incident.verification_started_at or merged_at
        try:
            with span(
                "verification.log_query",
                kind="client",
                attributes={
                    "log_group": incident.log_group or mapping.log_group or "",
                    "log_source": settings.verification_log_source,
                },
            ) as query_span:
                errors = fetch_errors(
                    start,
                    incident=incident,
                    mapping=mapping,
                    db_session=session,
                    aws_session=prefetched_aws_session,
                )
                set_span_attributes(query_span, {"log.event_count": len(errors)})
        except VerificationCredentialsError as exc:
            return _mark_missing_credentials(session, incident, str(exc))
        except VerificationFormatError as exc:
            return _mark_inconclusive(
                session,
                incident,
                reason=str(exc),
                expected_fingerprint=None,
                observed_fingerprints=[],
            )
        except Exception as exc:
            log.bind(error=str(exc)).exception("verification log query failed")
            if now >= (incident.verification_deadline or now):
                return _mark_inconclusive(
                    session,
                    incident,
                    reason=f"verification log query failed: {exc}",
                    expected_fingerprint=None,
                    observed_fingerprints=[],
                )
            return {"status": "pending", "error": str(exc)}

        expected_fingerprint = _expected_fingerprint(incident, mapping)
        if expected_fingerprint is None:
            return _mark_inconclusive(
                session,
                incident,
                reason="incident has no usable error fingerprint for verification",
                expected_fingerprint=None,
                observed_fingerprints=[],
            )

        observed: list[tuple[dict, str | None]] = [
            (record, _record_fingerprint(record, mapping)) for record in errors
        ]
        observed_fingerprints = sorted(
            {fingerprint for _, fingerprint in observed if fingerprint is not None}
        )
        match = next(
            (
                record
                for record, fingerprint in observed
                if fingerprint is not None
                and fingerprint == expected_fingerprint
            ),
            None,
        )
        if match is not None:
            incident.verification_status = "resurfaced"
            incident.status = "resurfaced"
            incident.fix_status = "resurfaced"
            _audit(
                session,
                incident,
                "verification.resurfaced",
                {
                    "error_fingerprint": expected_fingerprint,
                    "matching_event": {
                        "event_id": match.get("event_id", ""),
                        "timestamp": match.get("timestamp", ""),
                        "error_class": match.get("error_class", ""),
                        "file": match.get("file", ""),
                        "line": match.get("line", 0),
                        "message": str(match.get("message", ""))[:500],
                    },
                },
            )
            session.commit()
            _schedule_memory(incident, include_revert=True)
            revert = create_revert_pr(
                incident.incident_id,
                reason="Original error fingerprint reappeared during verification",
            )
            session.refresh(incident)
            send_gmail_event(
                event="resurfaced",
                incident=incident,
                pr_url=incident.pr_url,
                revert_pr_url=incident.revert_pr_url,
            )
            return {
                "status": "resurfaced",
                "incident_id": str(incident_id),
                "revert": revert,
            }

        if errors:
            format_mismatch = any(
                fingerprint is None for _, fingerprint in observed
            )
            if format_mismatch:
                reason = (
                    "log format could not be normalized to the expected "
                    "fingerprint format"
                )
            else:
                reason = (
                    "log fingerprints did not match the expected incident "
                    "fingerprint"
                )
            return _mark_inconclusive(
                session,
                incident,
                reason=reason,
                expected_fingerprint=expected_fingerprint,
                observed_fingerprints=observed_fingerprints,
            )

        deadline = incident.verification_deadline or now
        if now >= deadline:
            incident.verification_status = "verified"
            incident.status = "resolved"
            incident.fix_status = "resolved"
            incident.resolved_at = now
            _audit(
                session,
                incident,
                "verification.resolved",
                {
                    "error_fingerprint": expected_fingerprint,
                    "verification_deadline": (
                        incident.verification_deadline.isoformat()
                        if incident.verification_deadline
                        else ""
                    ),
                },
            )
            session.commit()
            _schedule_memory(incident)
            send_gmail_event(
                event="resolved",
                incident=incident,
                pr_url=incident.pr_url,
            )
            return {"status": "resolved", "incident_id": str(incident_id)}

        return {
            "status": "pending",
            "incident_id": str(incident_id),
            "deadline": incident.verification_deadline.isoformat()
            if incident.verification_deadline
            else None,
        }


def verify_incident(incident_id: uuid.UUID, *, now: datetime | None = None) -> dict:
    """Verify one incident with platform kill-switch and per-incident locking."""
    if platform_kill_switch_active():
        log.bind(incident_id=str(incident_id)).info(
            "verification skipped; platform kill switch is active"
        )
        return {"status": "paused", "incident_id": str(incident_id)}
    if not claim_incident(incident_id):
        if not incident_exists(incident_id):
            return {"status": "incident_missing"}
        log.bind(incident_id=str(incident_id)).info(
            "verification skipped; incident is locked by another worker"
        )
        return {"status": "locked", "incident_id": str(incident_id)}
    try:
        with span(
            "verification.check",
            kind="internal",
            attributes={"incident_id": str(incident_id)},
        ) as active:
            result = _verify_incident_locked(incident_id, now=now)
            set_span_attributes(
                active,
                {
                    "verification.status": str(result.get("status", "")),
                    "incident.thread_id": result.get("thread_id", ""),
                },
            )
            return result
    except Exception as exc:
        log.bind(
            incident_id=str(incident_id), error=str(exc)
        ).exception("verification run failed")
        return {
            "status": "error",
            "incident_id": str(incident_id),
            "error": str(exc),
        }
    finally:
        release_incident(incident_id)


def verify_pending() -> list[dict]:
    if platform_kill_switch_active():
        log.info("verification pass skipped; platform kill switch is active")
        return []
    set_tenant_context(None, platform_admin=True)
    lock_cutoff = stale_lock_cutoff()
    with SessionLocal() as session:
        incidents = session.execute(
            select(Incident).where(
                Incident.pr_number.is_not(None),
                or_(
                    Incident.verification_status.is_(None),
                    Incident.verification_status.in_(["pending", "verifying"]),
                ),
                Incident.status.notin_(["resolved", "resurfaced", "rejected"]),
                or_(
                    Incident.processing_lock.is_(False),
                    Incident.processing_lock_at.is_(None),
                    Incident.processing_lock_at < lock_cutoff,
                ),
            )
        ).scalars().all()
        ids = [incident.incident_id for incident in incidents]
    results: list[dict] = []
    for incident_id in ids:
        try:
            results.append(verify_incident(incident_id))
        except Exception as exc:
            log.bind(
                incident_id=str(incident_id), error=str(exc)
            ).exception("verification run failed")
            results.append(
                {
                    "status": "error",
                    "incident_id": str(incident_id),
                    "error": str(exc),
                }
            )
    return results
