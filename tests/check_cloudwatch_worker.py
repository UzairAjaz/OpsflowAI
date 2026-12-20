from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from unittest.mock import patch

from sqlalchemy import delete, select

from app.config import settings
from app.verification.service import fetch_errors
from db.models import (
    AuditLog,
    Incident,
    IngestionCursor,
    ProcessedAlert,
    ProjectEnvironmentRoute,
    RepositoryMapping,
    Tenant,
)
from db.session import SessionLocal
from worker.ingestion.cloudwatch_worker import RouteRef, poll_route


class FakeLogs:
    def __init__(self, event: dict) -> None:
        self.event = event

    def filter_log_events(self, **_kwargs):
        return {"events": [self.event]}


class FakeSession:
    def __init__(self, event: dict) -> None:
        self.logs = FakeLogs(event)

    def client(self, name: str):
        assert name == "logs"
        return self.logs


class CapturingLogs:
    def __init__(self, event: dict) -> None:
        self.event = event
        self.kwargs: dict = {}

    def filter_log_events(self, **kwargs):
        self.kwargs = kwargs
        return {"events": [self.event]}


class CapturingSession:
    def __init__(self, event: dict) -> None:
        self.logs = CapturingLogs(event)

    def client(self, name: str):
        assert name == "logs"
        return self.logs


def main() -> None:
    tenant_id = f"worker-test-{uuid.uuid4().hex[:8]}"
    service = f"worker-service-{uuid.uuid4().hex[:8]}"
    log_group = f"/opsflow/worker-test-{uuid.uuid4().hex[:8]}"
    now = datetime.now(timezone.utc)
    event = {
        "eventId": f"event-{uuid.uuid4().hex}",
        "timestamp": int(now.timestamp() * 1000),
        "logStreamName": "worker-test-stream",
        "message": json.dumps(
            {
                "level": "ERROR",
                "message": "unhandled exception",
                "error_class": "ZeroDivisionError",
                "file": "/app/app/projected_cost.py",
                "line": 6,
                "commit_sha": "a" * 40,
                "trace_id": "trace-worker-test",
                "request_id": "request-worker-test",
            }
        ),
    }

    with SessionLocal() as session:
        try:
            session.add(
                Tenant(
                    tenant_id=tenant_id,
                    name=f"Worker Test {tenant_id}",
                    slug=tenant_id,
                )
            )
            session.flush()
            mapping = RepositoryMapping(
                tenant_id=tenant_id,
                service=service,
                repo_full_name="UzairAjaz/Retriva-AI",
                target_branch="main",
                ingestion_mode="cloudwatch_poll",
                log_group=log_group,
            )
            session.add(mapping)
            session.flush()
            route = ProjectEnvironmentRoute(
                mapping_id=mapping.mapping_id,
                tenant_id=tenant_id,
                source_log_group=log_group,
                target_branch="main",
                environment="production",
            )
            session.add(route)
            session.commit()
            ref = RouteRef(
                route_id=route.route_id,
                tenant_id=tenant_id,
                mapping_id=mapping.mapping_id,
            )
        finally:
            session.rollback()

    try:
        with patch(
            "worker.ingestion.cloudwatch_worker.get_aws_credential",
            return_value=object(),
        ), patch(
            "worker.ingestion.cloudwatch_worker.aws_session_for_project",
            return_value=FakeSession(event),
        ):
            first = poll_route(ref, now=now)
            assert first.error is None, first.error
            assert first.events == 1
            assert first.incidents == 1

            with SessionLocal() as session:
                incidents = session.execute(
                    select(Incident).where(Incident.tenant_id == tenant_id)
                ).scalars().all()
                assert len(incidents) == 1
                assert incidents[0].service == service
                assert incidents[0].file_path == "app/projected_cost.py"
                assert incidents[0].line_number == 6

                cursor = session.get(IngestionCursor, ref.route_id)
                assert cursor is not None
                assert cursor.last_event_timestamp is not None

            second = poll_route(ref, now=now)
            assert second.error is None, second.error
            assert second.events == 1
            assert second.duplicates == 1
            with SessionLocal() as session:
                incidents = session.execute(
                    select(Incident).where(Incident.tenant_id == tenant_id)
                ).scalars().all()
                assert len(incidents) == 1
                alert = session.execute(
                    select(ProcessedAlert).where(
                        ProcessedAlert.tenant_id == tenant_id
                    )
                ).scalar_one()
                assert alert.count == 2

                mapping = session.execute(
                    select(RepositoryMapping).where(
                        RepositoryMapping.tenant_id == tenant_id
                    )
                ).scalar_one()
                assert mapping.ingestion_status == "ok"
                assert mapping.last_ingested_at is not None

            # Verification must use the incident's own log group and the
            # project-scoped AWS session rather than the legacy global group.
            verification_session = CapturingSession(event)
            old_source = settings.verification_log_source
            settings.verification_log_source = "cloudwatch"
            try:
                with patch(
                    "app.verification.service.aws_session_for_project",
                    return_value=verification_session,
                ):
                    errors = fetch_errors(
                        now,
                        incident=Incident(
                            thread_id=f"verify-{uuid.uuid4().hex[:8]}",
                            tenant_id=tenant_id,
                            log_group=log_group,
                        ),
                        mapping=mapping,
                        db_session=None,
                    )
                assert verification_session.logs.kwargs["logGroupName"] == log_group
                assert errors and errors[0]["error_class"] == "ZeroDivisionError"
            finally:
                settings.verification_log_source = old_source

            print("[ok] CloudWatch polling, cursor, dedupe, and verification routing checks passed")
    finally:
        with SessionLocal() as session:
            session.execute(
                delete(IngestionCursor).where(IngestionCursor.tenant_id == tenant_id)
            )
            session.execute(
                delete(ProcessedAlert).where(ProcessedAlert.tenant_id == tenant_id)
            )
            session.execute(
                delete(Incident).where(Incident.tenant_id == tenant_id)
            )
            session.execute(
                delete(AuditLog).where(AuditLog.tenant_id == tenant_id)
            )
            mapping = session.execute(
                select(RepositoryMapping).where(
                    RepositoryMapping.tenant_id == tenant_id
                )
            ).scalar_one_or_none()
            if mapping is not None:
                session.execute(
                    delete(ProjectEnvironmentRoute).where(
                        ProjectEnvironmentRoute.mapping_id == mapping.mapping_id
                    )
                )
                session.delete(mapping)
            tenant = session.get(Tenant, tenant_id)
            if tenant is not None:
                session.delete(tenant)
            session.commit()


if __name__ == "__main__":
    main()
