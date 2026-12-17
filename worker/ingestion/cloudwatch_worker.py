from __future__ import annotations

import argparse
import contextvars
import time
import uuid
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import boto3
from botocore.exceptions import BotoCoreError, ClientError
from sqlalchemy import select

from api.services.credentials import (
    CredentialError,
    aws_session_for_project,
    get_aws_credential,
)
from app.code_fix.kill_switch import platform_kill_switch_active
from app.code_fix.runner import run_code_fix
from app.config import settings
from db.models import IngestionCursor, RepositoryMapping, ProjectEnvironmentRoute
from db.session import SessionLocal
from db.tenant_context import set_tenant_context
from ingestion.cloudwatch_records import build_alert, parse_message
from ingestion.code_alerts import ingest_code_alert
from observability.logging import get_logger
from observability.tracing import (
    configure_tracing,
    force_flush_tracing,
    set_span_attributes,
    span,
)

log = get_logger(stage="ingestion.cloudwatch")


@dataclass(frozen=True)
class RouteRef:
    route_id: uuid.UUID
    tenant_id: str
    mapping_id: uuid.UUID


@dataclass
class RoutePollResult:
    route_id: uuid.UUID
    tenant_id: str
    mapping_id: uuid.UUID
    events: int = 0
    incidents: int = 0
    duplicates: int = 0
    failed: int = 0
    error: str | None = None


class FixDispatcher:
    """Run code fixes in background threads so polling remains responsive."""

    def __init__(self, max_workers: int | None = None) -> None:
        self._executor = ThreadPoolExecutor(
            max_workers=max(1, max_workers or settings.ingestion_fix_workers),
            thread_name_prefix="opsflow-fix",
        )

    def submit(self, incident_id: uuid.UUID, tenant_id: str) -> Future:
        context = contextvars.copy_context()

        def run_in_context() -> dict:
            return run_code_fix(incident_id, tenant_id=tenant_id)

        future = self._executor.submit(context.run, run_in_context)

        def _done(completed: Future) -> None:
            try:
                completed.result()
            except Exception:
                log.bind(incident_id=str(incident_id)).exception(
                    "background code fix failed"
                )

        future.add_done_callback(_done)
        return future

    def shutdown(self, *, wait: bool = True) -> None:
        self._executor.shutdown(wait=wait)


def _active_route_refs(tenant_id: str | None = None) -> list[RouteRef]:
    set_tenant_context(None, platform_admin=True)
    with SessionLocal() as session:
        statement = (
            select(
                ProjectEnvironmentRoute.route_id,
                ProjectEnvironmentRoute.tenant_id,
                ProjectEnvironmentRoute.mapping_id,
            )
            .join(
                RepositoryMapping,
                RepositoryMapping.mapping_id == ProjectEnvironmentRoute.mapping_id,
            )
            .where(
                ProjectEnvironmentRoute.enabled.is_(True),
                RepositoryMapping.enabled.is_(True),
                RepositoryMapping.ingestion_mode == "cloudwatch_poll",
            )
            .order_by(
                ProjectEnvironmentRoute.tenant_id,
                ProjectEnvironmentRoute.route_id,
            )
        )
        if tenant_id:
            statement = statement.where(
                ProjectEnvironmentRoute.tenant_id == tenant_id
            )
        return [
            RouteRef(route_id=row[0], tenant_id=row[1], mapping_id=row[2])
            for row in session.execute(statement).all()
        ]


def _set_project_status(
    session,
    mapping: RepositoryMapping,
    *,
    status: str,
    error: str | None = None,
    ingested_at: datetime | None = None,
) -> None:
    mapping.ingestion_status = status
    mapping.ingestion_last_error = (error or "")[:4000] or None
    if ingested_at is not None:
        mapping.last_ingested_at = ingested_at
    session.commit()


def _poll_route_impl(
    ref: RouteRef,
    *,
    dispatcher: FixDispatcher | None = None,
    now: datetime | None = None,
) -> RoutePollResult:
    now = now or datetime.now(timezone.utc)
    result = RoutePollResult(
        route_id=ref.route_id,
        tenant_id=ref.tenant_id,
        mapping_id=ref.mapping_id,
    )
    if platform_kill_switch_active():
        result.error = "platform_kill_switch"
        log.bind(
            tenant_id=ref.tenant_id,
            route_id=str(ref.route_id),
        ).info("route poll skipped; platform kill switch is active")
        return result

    set_tenant_context(ref.tenant_id)
    with SessionLocal() as session:
        route = session.get(ProjectEnvironmentRoute, ref.route_id)
        mapping = session.get(RepositoryMapping, ref.mapping_id)
        if route is None or mapping is None:
            result.error = "route or project no longer exists"
            return result

        credential = get_aws_credential(
            session,
            tenant_id=mapping.tenant_id,
            project_id=mapping.mapping_id,
        )
        platform_fallback = False
        if credential is None:
            if (
                settings.ingestion_platform_fallback
                and settings.environment == "local"
            ):
                platform_fallback = True
            else:
                _set_project_status(
                    session,
                    mapping,
                    status="missing_credentials",
                    error="No AWS credential is configured for this project.",
                )
                result.error = "missing_credentials"
                return result

        try:
            if platform_fallback:
                aws_session = boto3.Session(
                    profile_name=settings.aws_profile or None,
                    region_name=settings.aws_region,
                )
                log.bind(
                    tenant_id=mapping.tenant_id,
                    project_id=str(mapping.mapping_id),
                ).warning("using platform AWS credential fallback for ingestion")
            else:
                aws_session = aws_session_for_project(
                    session,
                    tenant_id=mapping.tenant_id,
                    project_id=mapping.mapping_id,
                )
                if aws_session is None:
                    raise CredentialError("Project credential could not be loaded.")
            logs = aws_session.client("logs")

            cursor = session.get(IngestionCursor, route.route_id)
            if cursor is None:
                cursor = IngestionCursor(
                    route_id=route.route_id,
                    tenant_id=mapping.tenant_id,
                )
                session.add(cursor)
            # Persist the cursor row before processing any events so a failed
            # event transaction can never roll back the route's cursor state.
            session.commit()

            if cursor.last_event_timestamp is None:
                start = now - timedelta(
                    minutes=settings.ingestion_initial_lookback_minutes
                )
            else:
                # Small overlap protects against clock/timestamp ordering gaps.
                start = cursor.last_event_timestamp - timedelta(seconds=2)

            # Fetch every CloudWatch page for this window before ingesting.
            events: list[dict] = []
            next_token: str | None = None
            seen_tokens: set[str] = set()
            while True:
                kwargs = {
                    "logGroupName": route.source_log_group,
                    "startTime": int(start.timestamp() * 1000),
                    "filterPattern": settings.ingestion_filter_pattern,
                    "limit": max(
                        1, min(settings.ingestion_max_events_per_poll, 10_000)
                    ),
                    "interleaved": True,
                }
                if next_token:
                    kwargs["nextToken"] = next_token
                response = logs.filter_log_events(**kwargs)
                events.extend(response.get("events", []))
                next_token = response.get("nextToken")
                if not next_token:
                    break
                if next_token in seen_tokens:
                    log.bind(
                        tenant_id=mapping.tenant_id,
                        route_id=str(route.route_id),
                        next_token=next_token,
                    ).warning("CloudWatch pagination returned a repeated nextToken")
                    break
                seen_tokens.add(next_token)
        except (CredentialError, ClientError, BotoCoreError) as exc:
            result.error = "aws_error"
            _set_project_status(
                session,
                mapping,
                status="error",
                error=str(exc),
            )
            log.bind(
                tenant_id=mapping.tenant_id,
                project_id=str(mapping.mapping_id),
                route_id=str(route.route_id),
                error=str(exc),
            ).exception("CloudWatch poll failed")
            return result
        except Exception as exc:
            # Unexpected provider/client failures isolate to this route.
            result.error = "poll_error"
            try:
                session.rollback()
            except Exception:
                pass
            _set_project_status(
                session,
                mapping,
                status="error",
                error=str(exc),
            )
            log.bind(
                tenant_id=mapping.tenant_id,
                project_id=str(mapping.mapping_id),
                route_id=str(route.route_id),
                error=str(exc),
            ).exception("CloudWatch poll failed unexpectedly")
            return result

        result.events = len(events)
        latest_timestamp: datetime | None = None
        latest_event_id: str | None = None
        processed_events = 0
        failed_events = 0
        incidents = 0
        duplicates = 0

        for event in events:
            try:
                record = parse_message(str(event.get("message") or ""))
                if record is None:
                    continue
                event_timestamp_ms = int(event.get("timestamp") or 0)
                alert = build_alert(
                    record,
                    tenant_id=mapping.tenant_id,
                    service=mapping.service,
                    environment=route.environment or "unknown",
                    log_group=route.source_log_group,
                    log_stream=str(event.get("logStreamName") or ""),
                    event_id=str(event.get("eventId") or ""),
                    event_timestamp_ms=event_timestamp_ms,
                )
                if alert is None:
                    continue

                with span(
                    "cloudwatch.event.ingest",
                    kind="consumer",
                    attributes={
                        "cloudwatch.event_id": str(event.get("eventId") or ""),
                        "tenant_id": mapping.tenant_id,
                    },
                ) as event_span:
                    ingest = ingest_code_alert(session, alert)
                    processed_events += 1
                    result.incidents += 1
                    incidents += 1
                    set_span_attributes(
                        event_span,
                        {
                            "incident.id": str(ingest.incident_id),
                            "cloudwatch.duplicate": ingest.duplicate,
                            "cloudwatch.analysis_only": ingest.analysis_only,
                        },
                    )
                    if ingest.duplicate:
                        result.duplicates += 1
                        duplicates += 1
                    elif not ingest.analysis_only and dispatcher is not None:
                        dispatcher.submit(ingest.incident_id, mapping.tenant_id)

                if event_timestamp_ms:
                    timestamp = datetime.fromtimestamp(
                        event_timestamp_ms / 1000,
                        tz=timezone.utc,
                    )
                    if latest_timestamp is None or timestamp > latest_timestamp:
                        latest_timestamp = timestamp
                        latest_event_id = str(event.get("eventId") or "")
            except Exception as exc:
                failed_events += 1
                result.failed += 1
                # If ingestion raised mid-transaction, clear the aborted
                # transaction so later events/routes can still be processed.
                try:
                    session.rollback()
                except Exception:
                    pass
                # One failed event must not stop the whole route, but the
                # cursor must not advance past it.
                log.bind(
                    tenant_id=mapping.tenant_id,
                    route_id=str(route.route_id),
                    event_id=str(event.get("eventId") or ""),
                    error=str(exc),
                ).exception("cloudwatch event ingestion failed")

        cursor.last_polled_at = now
        # Never advance the cursor when any event failed, and never jump it to
        # "now" on an empty poll. Only a clean poll that ingested at least one
        # event advances last_event_timestamp / last_event_id.
        if (
            failed_events == 0
            and processed_events > 0
            and latest_timestamp is not None
        ):
            cursor.last_event_timestamp = latest_timestamp
            cursor.last_event_id = latest_event_id

        if failed_events:
            result.error = "event_processing_failed"
            _set_project_status(
                session,
                mapping,
                status="error",
                error=f"{failed_events} CloudWatch event(s) failed to process",
            )
        else:
            _set_project_status(
                session,
                mapping,
                status="ok",
                error=None,
                ingested_at=now,
            )
        log.bind(
            tenant_id=mapping.tenant_id,
            project_id=str(mapping.mapping_id),
            route_id=str(route.route_id),
            events=result.events,
            incidents=incidents,
            duplicates=duplicates,
            failed=failed_events,
        ).info("CloudWatch route polled")
        return result


def poll_route(
    ref: RouteRef,
    *,
    dispatcher: FixDispatcher | None = None,
    now: datetime | None = None,
) -> RoutePollResult:
    with span(
        "cloudwatch.poll_route",
        kind="consumer",
        attributes={
            "tenant_id": ref.tenant_id,
            "route_id": str(ref.route_id),
            "project_id": str(ref.mapping_id),
        },
    ) as active:
        result = _poll_route_impl(ref, dispatcher=dispatcher, now=now)
        set_span_attributes(
            active,
            {
                "cloudwatch.events": result.events,
                "cloudwatch.incidents": result.incidents,
                "cloudwatch.duplicates": result.duplicates,
                "cloudwatch.failed": result.failed,
                "cloudwatch.error": result.error or "",
            },
        )
        return result


def poll_all(
    *,
    tenant_id: str | None = None,
    dispatcher: FixDispatcher | None = None,
    now: datetime | None = None,
) -> list[RoutePollResult]:
    if platform_kill_switch_active():
        log.info("CloudWatch polling pass skipped; platform kill switch is active")
        return []
    refs = _active_route_refs(tenant_id)
    results: list[RoutePollResult] = []
    for ref in refs:
        try:
            results.append(
                poll_route(ref, dispatcher=dispatcher, now=now)
            )
        except Exception as exc:
            log.bind(
                tenant_id=ref.tenant_id,
                route_id=str(ref.route_id),
                error=str(exc),
            ).exception("route poll crashed")
            results.append(
                RoutePollResult(
                    route_id=ref.route_id,
                    tenant_id=ref.tenant_id,
                    mapping_id=ref.mapping_id,
                    error="poll_crashed",
                )
            )
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description="Poll per-tenant CloudWatch logs")
    parser.add_argument("--once", action="store_true", help="Poll once and exit")
    parser.add_argument(
        "--skip-fix",
        action="store_true",
        help="Ingest incidents but do not start code fixes",
    )
    parser.add_argument("--tenant", default=None, help="Limit to one tenant")
    args = parser.parse_args()

    configure_tracing()
    dispatcher = (
        None
        if args.skip_fix or not settings.ingestion_run_code_fix
        else FixDispatcher()
    )
    log.bind(
        tenant=args.tenant or "*",
        poll_interval=settings.ingestion_poll_interval_seconds,
        run_code_fix=dispatcher is not None,
    ).info("CloudWatch ingestion worker starting")

    try:
        while True:
            # Checked before fetching any tenant routes/data.
            if platform_kill_switch_active():
                log.info("platform kill switch active; CloudWatch worker paused")
                if args.once:
                    break
                time.sleep(max(1, settings.ingestion_poll_interval_seconds))
                continue
            started = time.monotonic()
            try:
                results = poll_all(tenant_id=args.tenant, dispatcher=dispatcher)
            except Exception:
                log.exception("CloudWatch polling pass failed; will retry")
                if args.once:
                    break
                time.sleep(max(1, settings.ingestion_poll_interval_seconds))
                continue
            duration = round(time.monotonic() - started, 2)
            log.bind(
                routes=len(results),
                events=sum(item.events for item in results),
                incidents=sum(item.incidents for item in results),
                errors=sum(1 for item in results if item.error),
                failed=sum(item.failed for item in results),
                duration_seconds=duration,
            ).info("CloudWatch polling pass completed")
            if args.once:
                break
            time.sleep(max(1, settings.ingestion_poll_interval_seconds))
    except KeyboardInterrupt:
        log.info("CloudWatch ingestion worker stopped")
    finally:
        if dispatcher is not None:
            dispatcher.shutdown(wait=args.once)
        force_flush_tracing()


if __name__ == "__main__":
    main()
