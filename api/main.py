from __future__ import annotations

import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from api.routes.approvals import router as approvals_router
from api.routes.audit import router as audit_router
from api.routes.auth import router as auth_router
from api.routes.credentials import router as credentials_router
from api.routes.dashboard import router as dashboard_router
from api.routes.health import router as health_router
from api.routes.incidents import router as incidents_router
from api.routes.memory import router as memory_router
from api.routes.metrics import router as metrics_router
from api.routes.onboarding import router as onboarding_router
from api.routes.projects import router as projects_router
from api.routes.repository_health import router as repository_health_router
from api.routes.rulebooks import router as rulebooks_router
from api.routes.settings import router as settings_router
from api.routes.team import router as team_router
from api.routes.users import router as users_router
from api.routes.webhooks import router as webhooks_router
from api.routes.workspace import router as workspace_router
from api.routes.workspaces import router as workspaces_router
from app.config import settings
from db.session import engine
from observability.logging import configure_logging, get_logger
from observability.trace_context import attached_carrier_context
from observability.tracing import (
    configure_tracing,
    force_flush_tracing,
    set_span_attributes,
    span,
)

configure_logging(settings.log_level)

log = get_logger(stage="api")

@asynccontextmanager
async def lifespan(app: FastAPI):
    log.info("OpsFlow API starting")
    configure_tracing()
    yield
    force_flush_tracing()
    log.info("OpsFlow API stopped")

app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        origin.strip()
        for origin in settings.api_cors_origins.split(",")
        if origin.strip()
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(webhooks_router)
app.include_router(approvals_router)
app.include_router(auth_router)
app.include_router(audit_router)
app.include_router(credentials_router)
app.include_router(incidents_router)
app.include_router(memory_router)
app.include_router(dashboard_router)
app.include_router(health_router)
app.include_router(onboarding_router)
app.include_router(projects_router)
app.include_router(repository_health_router)
app.include_router(settings_router)
app.include_router(team_router)
app.include_router(users_router)
app.include_router(workspace_router)
app.include_router(workspaces_router)
app.include_router(rulebooks_router)
app.include_router(metrics_router)

@app.middleware("http")
async def security_headers_middleware(request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault(
        "Permissions-Policy", "camera=(), microphone=(), geolocation=()"
    )
    if request.url.path.startswith("/api/"):
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'none'; frame-ancestors 'none'; base-uri 'none'",
        )
    if request.url.path.startswith("/api/v1/auth"):
        response.headers.setdefault("Cache-Control", "no-store")
    if settings.environment == "production":
        response.headers.setdefault(
            "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
        )
    return response


@app.middleware("http")
async def request_logging_middleware(request, call_next):
    start = time.perf_counter()
    carrier: dict[str, str] = {}
    for header in ("traceparent", "tracestate"):
        value = request.headers.get(header)
        if value:
            carrier[header] = value
    with attached_carrier_context(carrier):
        with span(
            "http.request",
            kind="server",
            attributes={
                "http.request.method": request.method,
                "http.route": request.url.path,
            },
        ) as active:
            response = await call_next(request)
            duration_ms = round((time.perf_counter() - start) * 1000, 2)
            set_span_attributes(
                active,
                {
                    "http.response.status_code": response.status_code,
                    "duration_ms": duration_ms,
                },
            )
            get_logger(
                stage="http",
                method=request.method,
                path=request.url.path,
                status_code=response.status_code,
                duration_ms=duration_ms,
            ).info("request completed")
            return response

@app.get("/")
def root() -> dict:
    return {"service": settings.service_name, "version": app.version, "docs": "/docs"}

@app.get("/healthz")
def healthz() -> dict:

    return {"status": "ok"}

@app.get("/health")
def health() -> dict:
    return healthz()

@app.get("/readyz")
def readyz() -> dict:

    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except Exception:
        get_logger(stage="readiness").exception("database not ready")
        raise HTTPException(status_code=503, detail="database unavailable")
    return {"status": "ready", "database": "ok"}

if __name__ == "__main__":
    import uvicorn

    uvicorn.run("api.main:app", host=settings.api_host, port=settings.api_port)
