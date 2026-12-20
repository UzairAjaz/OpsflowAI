from __future__ import annotations

import json

from fastapi import APIRouter, HTTPException, Request
from starlette.concurrency import run_in_threadpool

from api.security import SIGNATURE_HEADER, verify_hmac_sha256
from api.services.repository_health import handle_github_push_event
from app.config import settings
from ingestion.schema import AlertValidationError
from ingestion.service import ingest_with_limits
from observability.logging import get_logger
from observability.tracing import set_span_attributes, span
from worker.queue import enqueue_incident

router = APIRouter(prefix="/api/v1/webhooks", tags=["webhooks"])

@router.post("/alert", status_code=202)
async def receive_alert(request: Request) -> dict:
    body = await request.body()
    signature = request.headers.get(SIGNATURE_HEADER)

    if not verify_hmac_sha256(settings.webhook_secret, body, signature):
        get_logger(stage="webhook").warning("rejected alert: invalid signature")
        raise HTTPException(status_code=401, detail="invalid signature")

    try:
        payload = json.loads(body)
    except json.JSONDecodeError:
        raise HTTPException(status_code=400, detail="invalid JSON body")

    try:
        with span("webhook.ingest_alert", kind="internal") as active:
            outcome = await run_in_threadpool(ingest_with_limits, payload)
            if outcome.result is not None:
                set_span_attributes(
                    active,
                    {
                        "alert.action": outcome.result.action,
                        "alert.service": outcome.result.alert.service,
                        "alert.severity": outcome.result.alert.severity,
                        "alert.tenant_id": outcome.result.alert.tenant_id,
                    },
                )
    except AlertValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    if outcome.rate_limited or outcome.result is None:
        raise HTTPException(status_code=429, detail="rate limit exceeded")

    result = outcome.result

    if result.action == "new":
        try:
            with span("webhook.enqueue_job", kind="producer"):
                await run_in_threadpool(
                    enqueue_incident,
                    result.alert.alerts_signature,
                    payload,
                    result.alert.tenant_id,
                )
        except Exception:
            get_logger(stage="webhook").exception("failed to enqueue incident job")

    get_logger(
        stage="webhook",
        source=result.alert.source,
        action=result.action,
        severity=result.alert.severity,
    ).info("alert ingested")

    return {
        "status": "accepted",
        "action": result.action,
        "severity": result.alert.severity,
        "source": result.alert.source,
        "service": result.alert.service,
        "group_key": result.group_key,
    }


@router.post("/github", status_code=202)
async def receive_github_webhook(request: Request) -> dict:
    body = await request.body()
    secret = settings.health_webhook_secret
    if not secret:
        raise HTTPException(
            status_code=503,
            detail="github webhook secret is not configured",
        )
    signature = request.headers.get("X-Hub-Signature-256")
    if not verify_hmac_sha256(secret, body, signature):
        get_logger(stage="webhook").warning(
            "rejected github webhook: invalid signature"
        )
        raise HTTPException(status_code=401, detail="invalid signature")

    event = (request.headers.get("X-GitHub-Event") or "").strip().lower()
    if event == "ping":
        return {"status": "pong"}
    if event != "push":
        return {"status": "ignored", "event": event or "unknown"}
    try:
        payload = json.loads(body)
    except json.JSONDecodeError:
        raise HTTPException(status_code=400, detail="invalid JSON body")
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="invalid JSON body")

    with span("webhook.github_push", kind="internal") as active:
        result = await run_in_threadpool(handle_github_push_event, payload)
        repository = payload.get("repository")
        full_name = (
            str(repository.get("full_name") or "")
            if isinstance(repository, dict)
            else ""
        )
        set_span_attributes(
            active,
            {
                "github.repository": full_name,
                "github.ref": str(payload.get("ref") or ""),
                "health.queued": int(result.get("queued", 0) or 0),
            },
        )
    get_logger(stage="webhook", repository=full_name).info(
        "github webhook processed"
    )
    return result
