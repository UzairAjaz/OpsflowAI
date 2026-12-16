from __future__ import annotations

import base64
import gzip
import importlib.util
import json
import os
import pathlib
import uuid

from sqlalchemy import delete, func, select, text

from app.config import settings
from db.models import (
    AuditLog,
    Incident,
    ProcessedAlert,
    RepositoryMapping,
    Tenant,
)
from db.session import SessionLocal, engine
from ingestion.code_alert_schema import CodeAlertMessage
from ingestion.code_alerts import ingest_code_alert
from ingestion.schema import normalize_alert
from ingestion.service import process_alert
from worker.consumers.alert_consumer import handle_message

HANDLER_PATH = (
    pathlib.Path(__file__).resolve().parents[1]
    / "lambda"
    / "cloudwatch_forwarder"
    / "handler.py"
)


def _cleanup(tenant_ids: list[str]) -> None:
    with SessionLocal() as session:
        for tenant_id in tenant_ids:
            session.execute(
                delete(ProcessedAlert).where(ProcessedAlert.tenant_id == tenant_id)
            )
            session.execute(delete(AuditLog).where(AuditLog.tenant_id == tenant_id))
            session.execute(delete(Incident).where(Incident.tenant_id == tenant_id))
            session.execute(
                delete(RepositoryMapping).where(
                    RepositoryMapping.tenant_id == tenant_id
                )
            )
            session.execute(delete(Tenant).where(Tenant.tenant_id == tenant_id))
        session.commit()


def main() -> None:
    suffix = uuid.uuid4().hex[:8]
    tenant_a = f"ingest-a-{suffix}"
    tenant_b = f"ingest-b-{suffix}"
    tenant_ids = [tenant_a, tenant_b]
    service = f"ingestion-identity-{suffix}"
    generic_service = f"ingestion-generic-{suffix}"
    old_sqs_tenant = settings.sqs_alert_tenant_id
    old_sqs_service = settings.sqs_alert_service
    old_sqs_environment = settings.sqs_alert_environment
    old_sqs_log_group = settings.sqs_alert_log_group

    with SessionLocal() as session:
        session.add_all(
            [
                Tenant(tenant_id=tenant_a, name=f"Ingest A {suffix}", slug=tenant_a),
                Tenant(tenant_id=tenant_b, name=f"Ingest B {suffix}", slug=tenant_b),
            ]
        )
        session.flush()
        session.add_all(
            [
                RepositoryMapping(
                    tenant_id=tenant_a,
                    service=service,
                    repo_full_name="example/ingestion-a",
                    target_branch="main",
                    enabled=True,
                ),
                RepositoryMapping(
                    tenant_id=tenant_b,
                    service=service,
                    repo_full_name="example/ingestion-b",
                    target_branch="main",
                    enabled=True,
                ),
            ]
        )
        session.commit()

    try:
        # --- 1. DB constraint includes tenant_id -------------------------
        with engine.connect() as connection:
            constraint = connection.execute(
                text(
                    "SELECT conname, pg_get_constraintdef(oid) "
                    "FROM pg_constraint "
                    "WHERE conrelid = 'processed_alerts'::regclass "
                    "AND conname = 'uq_processed_alerts_tenant_signature'"
                )
            ).one_or_none()
            assert constraint is not None, "missing tenant-scoped processed_alerts constraint"
            assert "tenant_id" in constraint[1] and "alerts_signature" in constraint[1]
        print("db        -> processed_alerts unique constraint includes tenant_id")

        # --- 2. Code alert dedupe is tenant-scoped and creates isolated incidents
        common = {
            "source": "cloudwatch",
            "service": service,
            "environment": "production",
            "log_group": f"/opsflow/{service}",
            "log_stream": service,
            "event_id": "shared-event-id",
            "commit_sha": "a" * 40,
            "level": "ERROR",
            "error_class": "KeyError",
            "message": "customer_id missing from payment payload",
            "stack_trace": (
                "Traceback (most recent call last):\n"
                '  File "/app/app/payments.py", line 42, in charge\n'
                "    customer = payload[\\\"customer_id\\\"]\n"
                "KeyError: 'customer_id'"
            ),
            "file": "app/payments.py",
            "line": 42,
            "trace_id": "trace-same",
            "request_id": "request-same",
            "analysis_only": True,
        }
        alert_a = CodeAlertMessage(tenant_id=tenant_a, **common)
        alert_b = CodeAlertMessage(tenant_id=tenant_b, **common)
        assert alert_a.fingerprint == alert_b.fingerprint
        assert alert_a.dedupe_key != alert_b.dedupe_key

        # Caller-supplied dedupe_key must be ignored and recomputed per tenant.
        forged = CodeAlertMessage.model_validate(
            {
                "tenant_id": tenant_b,
                **common,
                "dedupe_key": alert_a.dedupe_key,
            }
        )
        assert forged.dedupe_key == alert_b.dedupe_key
        assert forged.dedupe_key != alert_a.dedupe_key

        with SessionLocal() as session:
            result_a = ingest_code_alert(session, alert_a)
            assert result_a.duplicate is False
            result_b = ingest_code_alert(session, alert_b)
            assert result_b.duplicate is False
            assert result_a.incident_id != result_b.incident_id
            assert result_a.thread_id != result_b.thread_id

            incident_a = session.get(Incident, result_a.incident_id)
            incident_b = session.get(Incident, result_b.incident_id)
            assert incident_a is not None and incident_a.tenant_id == tenant_a
            assert incident_b is not None and incident_b.tenant_id == tenant_b
            assert incident_a.service == service and incident_b.service == service
            assert incident_a.error_fingerprint == incident_b.error_fingerprint
            assert incident_a.dedupe_key == alert_a.dedupe_key
            assert incident_b.dedupe_key == alert_b.dedupe_key

            alerts = session.execute(
                select(ProcessedAlert).where(
                    ProcessedAlert.tenant_id.in_([tenant_a, tenant_b]),
                    ProcessedAlert.service == service,
                )
            ).scalars().all()
            assert len(alerts) == 2
            assert {row.tenant_id for row in alerts} == {tenant_a, tenant_b}
            assert len({row.alerts_signature for row in alerts}) == 2

            # Replaying the exact same alert for Tenant A deduplicates.
            replay_a = ingest_code_alert(
                session, CodeAlertMessage(tenant_id=tenant_a, **common)
            )
            assert replay_a.duplicate is True
            assert replay_a.incident_id == result_a.incident_id
            incident_count = session.execute(
                select(func.count())
                .select_from(Incident)
                .where(Incident.tenant_id.in_([tenant_a, tenant_b]))
            ).scalar_one()
            assert incident_count == 2
            alert_a_row = session.execute(
                select(ProcessedAlert).where(
                    ProcessedAlert.tenant_id == tenant_a,
                    ProcessedAlert.alerts_signature == alert_a.dedupe_key,
                )
            ).scalar_one()
            assert alert_a_row.count == 2
            alert_b_row = session.execute(
                select(ProcessedAlert).where(
                    ProcessedAlert.tenant_id == tenant_b,
                    ProcessedAlert.alerts_signature == alert_b.dedupe_key,
                )
            ).scalar_one()
            assert alert_b_row.count == 1
        print("code path -> A/B incidents isolated; same-tenant replay deduplicated")

        # --- 3. Generic ingestion signatures are tenant-scoped ----------
        generic_payload = {
            "source": "cloudwatch",
            "service": generic_service,
            "tenant_id": tenant_b,  # spoofed payload field, overridden below
            "error_class": "OOMKilled",
            "severity_hint": "critical",
            "raw_log": "container exited with code 137",
            "event_id": "shared-generic-event",
        }
        generic_a = normalize_alert(generic_payload, trusted_tenant_id=tenant_a)
        generic_b = normalize_alert(generic_payload, trusted_tenant_id=tenant_b)
        assert generic_a.tenant_id == tenant_a
        assert generic_b.tenant_id == tenant_b
        assert generic_a.alerts_signature != generic_b.alerts_signature

        with SessionLocal() as session:
            first_a = process_alert(
                session, generic_payload, trusted_tenant_id=tenant_a, trusted_service=generic_service
            )
            first_b = process_alert(
                session, generic_payload, trusted_tenant_id=tenant_b, trusted_service=generic_service
            )
            replay_generic = process_alert(
                session, generic_payload, trusted_tenant_id=tenant_a, trusted_service=generic_service
            )
            assert first_a.action == "new"
            assert first_b.action == "new"
            assert replay_generic.action == "duplicate"
            assert first_a.alert.alerts_signature != first_b.alert.alerts_signature
            generic_rows = session.execute(
                select(ProcessedAlert).where(
                    ProcessedAlert.service == generic_service,
                    ProcessedAlert.tenant_id.in_([tenant_a, tenant_b]),
                )
            ).scalars().all()
            assert len(generic_rows) == 2
        print("generic   -> tenant-scoped signatures prevent cross-tenant collisions")

        # --- 4. Lambda ignores spoofed identity fields in raw logs ------
        os.environ["ALERT_QUEUE_URL"] = (
            "https://sqs.ap-southeast-2.amazonaws.com/000000000000/test"
        )
        os.environ["AWS_DEFAULT_REGION"] = "ap-southeast-2"
        os.environ["AWS_REGION"] = "ap-southeast-2"
        os.environ["AWS_ACCESS_KEY_ID"] = "test"
        os.environ["AWS_SECRET_ACCESS_KEY"] = "test"
        os.environ["AWS_EC2_METADATA_DISABLED"] = "true"
        os.environ["DEFAULT_TENANT_ID"] = tenant_a
        os.environ["ENVIRONMENT"] = "production"
        os.environ["SERVICE_NAME"] = service
        trusted_log_group = f"/trusted/{suffix}/prod"
        os.environ["SERVICE_LOG_GROUP_MAP"] = json.dumps(
            {trusted_log_group: service}
        )
        spec = importlib.util.spec_from_file_location(
            "opsflow_lambda_ingestion_identity", HANDLER_PATH
        )
        assert spec is not None and spec.loader is not None
        handler_module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(handler_module)

        raw_record = {
            "level": "ERROR",
            "message": "spoofed identity check",
            "error_class": "RuntimeError",
            "file": "app/worker.py",
            "line": 7,
            "commit_sha": "b" * 40,
            "tenant_id": tenant_b,
            "service": "spoofed-service",
            "environment": "spoofed-env",
        }
        cloudwatch_payload = {
            "messageType": "DATA_MESSAGE",
            "logGroup": trusted_log_group,
            "logStream": "trusted-stream",
            "logEvents": [
                {
                    "id": "evt-1",
                    "timestamp": 1_700_000_000_000,
                    "message": json.dumps(raw_record),
                }
            ],
        }
        event = {
            "awslogs": {
                "data": base64.b64encode(
                    gzip.compress(json.dumps(cloudwatch_payload).encode("utf-8"))
                ).decode("ascii")
            }
        }
        captured: list[dict] = []
        original_send = handler_module._send_batch
        handler_module._send_batch = lambda messages: (
            captured.extend(messages),
            len(messages),
        )[1]
        try:
            result = handler_module.handler(event, None)
        finally:
            handler_module._send_batch = original_send
        assert result["forwarded"] == 1, result
        assert len(captured) == 1
        forwarded = captured[0]
        assert forwarded["tenant_id"] == tenant_a
        assert forwarded["service"] == service
        assert forwarded["environment"] == "production"
        assert forwarded["log_group"] == trusted_log_group
        print("lambda    -> spoofed raw tenant/service/environment ignored")

        # --- 5. Legacy SQS consumer resolves trusted queue identity ------
        settings.sqs_alert_tenant_id = tenant_a
        settings.sqs_alert_service = service
        settings.sqs_alert_environment = "production"
        settings.sqs_alert_log_group = f"/trusted/{suffix}/sqs"
        sqs_payload = {
            **common,
            "tenant_id": tenant_b,
            "service": "spoofed-service",
            "environment": "spoofed-env",
            "log_group": "/spoofed/log/group",
            "message": "trusted SQS identity check",
            "file": "app/sqs_identity.py",
            "line": 11,
        }
        handle_message({"Body": json.dumps(sqs_payload), "MessageAttributes": {}})
        with SessionLocal() as session:
            sqs_incident = session.execute(
                select(Incident).where(
                    Incident.tenant_id == tenant_a,
                    Incident.error_message == "trusted SQS identity check",
                )
            ).scalar_one()
            assert sqs_incident.service == service
            assert sqs_incident.environment == "production"
            assert sqs_incident.log_group == f"/trusted/{suffix}/sqs"
            assert session.execute(
                select(func.count())
                .select_from(Incident)
                .where(
                    Incident.tenant_id == tenant_b,
                    Incident.error_message == "trusted SQS identity check",
                )
            ).scalar_one() == 0
        print("sqs       -> payload spoofing overridden by trusted queue config")

        print(
            "[ok] ingestion identity & tenant-scoped dedupe checks passed "
            "(A/B isolation, same-tenant dedupe, DB constraint, lambda/SQS trust)"
        )
    finally:
        settings.sqs_alert_tenant_id = old_sqs_tenant
        settings.sqs_alert_service = old_sqs_service
        settings.sqs_alert_environment = old_sqs_environment
        settings.sqs_alert_log_group = old_sqs_log_group
        _cleanup(tenant_ids)
        with SessionLocal() as session:
            remaining = session.execute(
                select(func.count())
                .select_from(Incident)
                .where(Incident.tenant_id.in_(tenant_ids))
            ).scalar_one()
            assert remaining == 0


if __name__ == "__main__":
    main()
