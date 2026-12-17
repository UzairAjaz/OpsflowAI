from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeoutError
from datetime import datetime, timezone

import httpx
from botocore.exceptions import BotoCoreError, ClientError
from redis import Redis
from sqlalchemy import text

from api.schemas.health import HealthResponse, IntegrationHealth
from api.services.aws import queue_depth, resolve_dlq_url, sqs_client
from app.config import settings
from db.session import engine

_CACHE_SECONDS = 15
_cache: tuple[float, HealthResponse] | None = None
_cache_lock = threading.Lock()


def _postgres() -> IntegrationHealth:
    started = time.perf_counter()
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return IntegrationHealth(
            name="Postgres",
            status="ok",
            latency_ms=int((time.perf_counter() - started) * 1000),
            detail="database reachable",
        )
    except Exception as exc:
        return IntegrationHealth(
            name="Postgres",
            status="down",
            latency_ms=int((time.perf_counter() - started) * 1000),
            detail=str(exc)[:200],
        )


def _redis() -> IntegrationHealth:
    started = time.perf_counter()
    try:
        client = Redis.from_url(
            settings.redis_url,
            socket_connect_timeout=2,
            socket_timeout=2,
        )
        client.ping()
        return IntegrationHealth(
            name="Redis",
            status="ok",
            latency_ms=int((time.perf_counter() - started) * 1000),
            detail="cache reachable",
        )
    except Exception as exc:
        return IntegrationHealth(
            name="Redis",
            status="down",
            latency_ms=int((time.perf_counter() - started) * 1000),
            detail=str(exc)[:200],
        )


def _sqs() -> IntegrationHealth:
    started = time.perf_counter()
    if not settings.sqs_alert_queue_url:
        return IntegrationHealth(
            name="SQS",
            status="unknown",
            detail="SQS_ALERT_QUEUE_URL is not configured",
        )
    try:
        client = sqs_client()
        main_depth = queue_depth(client, settings.sqs_alert_queue_url)
        dlq_url = resolve_dlq_url(client)
        dlq = queue_depth(client, dlq_url) if dlq_url else None
        return IntegrationHealth(
            name="SQS",
            status="ok",
            latency_ms=int((time.perf_counter() - started) * 1000),
            detail=f"main={main_depth}; dlq={dlq if dlq is not None else 'n/a'}",
        )
    except (BotoCoreError, ClientError) as exc:
        code = (
            exc.response.get("Error", {}).get("Code", type(exc).__name__)
            if isinstance(exc, ClientError)
            else type(exc).__name__
        )
        return IntegrationHealth(
            name="SQS",
            status="down",
            latency_ms=int((time.perf_counter() - started) * 1000),
            detail=str(code)[:200],
        )
    except Exception as exc:
        return IntegrationHealth(
            name="SQS",
            status="down",
            latency_ms=int((time.perf_counter() - started) * 1000),
            detail=str(exc)[:200],
        )


def _ollama() -> IntegrationHealth:
    started = time.perf_counter()
    try:
        response = httpx.get(
            f"{settings.ollama_base_url.rstrip('/')}/api/tags",
            timeout=2,
        )
        response.raise_for_status()
        models = {
            str(item.get("name", "")) for item in response.json().get("models", [])
        }
        model = settings.ollama_code_model
        present = model in models
        return IntegrationHealth(
            name="Ollama",
            status="ok" if present else "degraded",
            latency_ms=int((time.perf_counter() - started) * 1000),
            detail=(
                f"{model} available"
                if present
                else f"{model} not installed ({len(models)} models available)"
            ),
        )
    except Exception as exc:
        return IntegrationHealth(
            name="Ollama",
            status="down",
            latency_ms=int((time.perf_counter() - started) * 1000),
            detail=str(exc)[:200],
        )


def get_health(*, force: bool = False) -> HealthResponse:
    global _cache
    with _cache_lock:
        now = time.monotonic()
        if not force and _cache is not None and now < _cache[0]:
            return _cache[1]
        checks = [
            ("Postgres", _postgres),
            ("Redis", _redis),
            ("SQS", _sqs),
            ("Ollama", _ollama),
        ]
        executor = ThreadPoolExecutor(max_workers=len(checks))
        futures = [(name, executor.submit(check)) for name, check in checks]
        integrations: list[IntegrationHealth] = []
        for name, future in futures:
            try:
                integrations.append(future.result(timeout=3))
            except FutureTimeoutError:
                integrations.append(
                    IntegrationHealth(
                        name=name,
                        status="down",
                        detail="health check timed out",
                    )
                )
        executor.shutdown(wait=False)
        response = HealthResponse(
            checked_at=datetime.now(timezone.utc),
            integrations=integrations,
        )
        _cache = (now + _CACHE_SECONDS, response)
        return response


__all__ = ["get_health"]
