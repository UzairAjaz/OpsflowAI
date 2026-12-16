from __future__ import annotations

import argparse
import json

from app.code_fix.kill_switch import platform_kill_switch_active
from app.config import settings
from db.session import SessionLocal
from ingestion.code_alert_schema import CodeAlertMessage
from ingestion.code_alerts import ingest_code_alert
from observability.logging import get_logger
from worker.consumers.base import SqsConsumer

log = get_logger(stage="consumer.alert")


def handle_message(message: dict) -> None:
    if platform_kill_switch_active():
        log.bind(message_id=message.get("MessageId")).info(
            "platform kill switch active; skipping SQS alert"
        )
        return
    payload = json.loads(message["Body"])
    alert = CodeAlertMessage.model_validate(payload)

    # Resolve identity from trusted queue configuration, never from the raw
    # message payload (which may contain spoofed tenant/service/log fields).
    tenant_id = (settings.sqs_alert_tenant_id or "").strip()
    service = (settings.sqs_alert_service or "").strip()
    if not tenant_id:
        raise ValueError("SQS_ALERT_TENANT_ID is not configured")
    if not service:
        attributes = message.get("MessageAttributes")
        if isinstance(attributes, dict):
            service_attr = attributes.get("service")
            if isinstance(service_attr, dict):
                service = str(service_attr.get("StringValue") or "").strip()
    if not service:
        raise ValueError("SQS_ALERT_SERVICE is not configured")
    alert = alert.with_trusted_identity(
        tenant_id=tenant_id,
        service=service,
        environment=(settings.sqs_alert_environment or "").strip() or None,
        log_group=(settings.sqs_alert_log_group or "").strip() or None,
    )

    with SessionLocal() as session:
        result = ingest_code_alert(session, alert)

    if not settings.code_fix_enabled:
        log.bind(
            tenant_id=alert.tenant_id,
            service=alert.service,
            thread_id=result.thread_id,
            routing_source=result.routing_source,
            target_branch=result.target_branch,
        ).info("code fix disabled; incident stored analysis-only")
    elif result.analysis_only:
        log.bind(
            tenant_id=alert.tenant_id,
            service=alert.service,
            thread_id=result.thread_id,
            routing_source=result.routing_source,
            target_branch=result.target_branch,
        ).info("incident held without a code fix")
    else:
        from app.code_fix.runner import run_code_fix

        fix_result = run_code_fix(result.incident_id, tenant_id=alert.tenant_id)
        log.bind(
            tenant_id=alert.tenant_id,
            service=alert.service,
            thread_id=result.thread_id,
            fix_status=fix_result.get("status"),
            routing_source=result.routing_source,
            target_branch=result.target_branch,
        ).info("code fix run completed")

    log.bind(
        tenant_id=alert.tenant_id,
        service=alert.service,
        incident_id=str(result.incident_id),
        thread_id=result.thread_id,
        duplicate=result.duplicate,
        analysis_only=result.analysis_only,
        file_path=result.file_path,
        routing_source=result.routing_source,
        target_branch=result.target_branch,
    ).info("code alert processed")


def main() -> None:
    parser = argparse.ArgumentParser(description="Consume OpsFlow alerts from SQS")
    parser.add_argument("--once", action="store_true", help="Process one poll and exit")
    args = parser.parse_args()

    if not settings.sqs_alert_queue_url:
        raise SystemExit("SQS_ALERT_QUEUE_URL is not configured")

    log.bind(
        queue_url=settings.sqs_alert_queue_url,
        region=settings.aws_region,
        code_fix_enabled=settings.code_fix_enabled,
        analysis_only=settings.code_fix_analysis_only,
    ).info("starting alert consumer")

    consumer = SqsConsumer(
        queue_url=settings.sqs_alert_queue_url,
        handler=handle_message,
        region=settings.aws_region,
        profile=settings.aws_profile,
        wait_time_seconds=settings.sqs_wait_time_seconds,
        visibility_timeout_seconds=settings.sqs_visibility_timeout_seconds,
        max_messages=settings.sqs_max_messages,
        heartbeat_seconds=settings.sqs_heartbeat_seconds,
    )
    processed = consumer.run(once=args.once)
    print(f"processed {processed} SQS message(s)")


if __name__ == "__main__":
    main()
