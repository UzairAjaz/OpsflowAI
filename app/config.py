from __future__ import annotations

from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parent.parent

load_dotenv(PROJECT_ROOT / ".env")

class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    environment: Literal["local", "staging", "production"] = Field(default="local")
    app_name: str = Field(default="OpsFlow AI API")
    app_version: str = Field(default="0.1.0")
    service_name: str = Field(default="opsflow-api")
    log_level: str = Field(default="INFO")

    ollama_model: str = Field(default="qwen2.5:3b")
    ollama_base_url: str = Field(default="http://localhost:11434")
    llm_temperature: float = Field(default=0.0)

    embedding_backend: Literal["ollama", "fake"] = Field(default="ollama")
    embedding_model: str = Field(default="nomic-embed-text")
    embedding_dimensions: int = Field(default=768)
    embedding_chunk_size: int = Field(default=800)
    embedding_chunk_overlap: int = Field(default=100)

    max_loops: int = Field(default=3)
    confidence_threshold: int = Field(default=70)
    web_max_results: int = Field(default=5)

    dry_run: bool = Field(default=True)
    auto_approve: bool = Field(default=False)
    code_fix_enabled: bool = Field(default=False)
    code_fix_analysis_only: bool = Field(default=True)
    checkpoint_db: str = Field(default="opsflow.sqlite")

    # Zero-cost local SQS ingestion
    aws_profile: str = Field(default="default")
    aws_region: str = Field(default="eu-north-1")
    sqs_alert_queue_url: str = Field(default="")
    sqs_dlq_queue_url: str = Field(default="")
    sqs_wait_time_seconds: int = Field(default=20)
    sqs_visibility_timeout_seconds: int = Field(default=900)
    sqs_max_messages: int = Field(default=1)
    sqs_heartbeat_seconds: int = Field(default=120)

    # GitHub App / local code-fix execution
    github_app_id: int = Field(default=0)
    github_installation_id: int = Field(default=0)
    github_app_private_key_path: str = Field(default="")
    github_repo: str = Field(default="UzairAjaz/Retriva-AI")
    github_base_branch: str = Field(default="main")
    github_api_url: str = Field(default="https://api.github.com")
    github_max_files: int = Field(default=3)
    github_max_diff_lines: int = Field(default=200)
    github_denied_paths: str = Field(
        default=".github/workflows/,migrations/,alembic/,auth/,payments/"
    )
    ollama_code_model: str = Field(default="qwen2.5-coder:3b")
    ollama_code_timeout_seconds: int = Field(default=900)
    code_fix_test_timeout_seconds: int = Field(default=300)
    code_fix_test_output_chars: int = Field(default=20_000)
    github_retry_attempts: int = Field(default=3)
    # Legacy code-fix total attempts (1 initial + retries); default 3 = 2 retries.
    ollama_retry_attempts: int = Field(default=3, ge=1, le=10)
    # Structured-output guardrails: additional retries after the first attempt.
    llm_max_retries: int = Field(default=2, ge=0, le=5)
    llm_retry_base_delay_seconds: float = Field(default=1.0, ge=0.0, le=60.0)
    llm_retry_max_delay_seconds: float = Field(default=8.0, ge=0.0, le=120.0)
    llm_retry_backoff_multiplier: float = Field(default=2.0, ge=1.0, le=10.0)

    # Proactive Repository Health Agent / multi-agent platform
    health_agent_enabled: bool = Field(default=False)
    health_queue_name: str = Field(default="health")
    health_scheduler_poll_seconds: int = Field(default=60, ge=1)
    health_scan_interval_minutes: int = Field(default=1440, ge=1)
    health_max_files: int = Field(default=500, ge=1, le=5000)
    health_max_file_bytes: int = Field(default=200_000, ge=1024)
    health_max_prs_per_scan: int = Field(default=3, ge=0, le=20)
    health_ci_timeout_seconds: int = Field(default=120, ge=0)
    health_required_checks: str = Field(default="test,lint")
    health_scan_lock_stale_seconds: int = Field(default=1800, ge=60)
    health_llm_enabled: bool = Field(default=False)
    health_llm_max_files: int = Field(default=12, ge=0, le=100)
    health_llm_max_file_chars: int = Field(default=60_000, ge=1000)
    health_llm_max_seconds: int = Field(default=300, ge=0)
    health_webhook_secret: str = Field(default="")
    health_notifications_enabled: bool = Field(default=False)

    # Institutional memory & self-improving remediation
    memory_enabled: bool = Field(default=False)
    memory_queue_name: str = Field(default="memory")
    memory_shadow_mode: bool = Field(default=True)
    memory_max_results: int = Field(default=5, ge=1, le=20)
    memory_max_context_chars: int = Field(default=2500, ge=200, le=20000)
    memory_timeout_seconds: float = Field(default=3.0, ge=0.1, le=60.0)
    memory_embed_timeout_seconds: float = Field(default=15.0, ge=0.5, le=120.0)
    memory_min_score: float = Field(default=0.05, ge=0.0, le=1.0)
    memory_retention_days: int = Field(default=0, ge=0)
    memory_postmortem_use_llm: bool = Field(default=True)

    # Phase 3: post-merge verification and local Gmail notifications
    manager_email: str = Field(default="uzairejaz987@gmail.com")
    smtp_email: str = Field(default="")
    smtp_app_password: str = Field(default="")
    verification_log_group: str = Field(default="/opsflow/retriva-api")
    verification_log_source: Literal["cloudwatch", "file"] = Field(
        default="cloudwatch"
    )
    verification_log_file: str = Field(default="")
    verification_window_minutes: int = Field(default=15)
    verification_poll_interval_seconds: int = Field(default=60)
    verification_filter_pattern: str = Field(
        default='{ ($.level = "ERROR" || $.level = "CRITICAL" || $.level = "FATAL" || $.level = "EXCEPTION") }'
    )

    api_host: str = Field(default="0.0.0.0")
    api_port: int = Field(default=8000)
    api_cors_origins: str = Field(
        default="http://localhost:5173,http://127.0.0.1:5173"
    )
    api_max_page_size: int = Field(default=100)

    database_url: str = Field(
        default="postgresql+psycopg://opsflow:opsflow@localhost:5432/opsflow"
    )

    redis_url: str = Field(default="redis://localhost:6379/0")

    checkpointer: Literal["memory", "postgres"] = Field(default="memory")

    queue_name: str = Field(default="incidents")
    queue_result_ttl_seconds: int = Field(default=300)
    queue_failure_ttl_seconds: int = Field(default=300)
    reports_dir: str = Field(default="reports")
    deploy_k8s_dir: str = Field(default="deploy/k8s")

    webhook_secret: str = Field(default="dev-secret-change-me")
    webhook_signature_header: str = Field(default="X-Signature")

    alert_rate_limit_per_minute: int = Field(default=50)
    alert_rate_limit_window_seconds: int = Field(default=60)
    alert_dedupe_window_seconds: int = Field(default=300)

    severity_use_llm: bool = Field(default=False)

    kb_backend: Literal["none", "tenant_http", "fake"] = Field(default="none")
    kb_fallback_enabled: bool = Field(default=True)
    kb_namespace_prefix: str = Field(default="tenant_")
    kb_timeout_seconds: float = Field(default=5.0)
    tenant_kb_base_url: str = Field(default="http://localhost:9200")
    tenant_kb_api_key: str = Field(default="")
    tenant_kb_search_path: str = Field(default="/v1/search")
    live_connector_base_url: str = Field(default="")
    live_connector_api_key: str = Field(default="")
    live_connector_search_path: str = Field(default="/v1/search")
    rulebook_retrieval_enabled: bool = Field(default=True)

    history_preference_threshold: float = Field(default=0.7)

    sandbox_backend: Literal["docker", "local", "fake"] = Field(default="docker")
    sandbox_image: str = Field(default="alpine:3.20")
    sandbox_timeout_seconds: int = Field(default=30)
    sandbox_memory_limit: str = Field(default="256m")
    sandbox_cpus: str = Field(default="0.5")
    sandbox_network: bool = Field(default=False)
    sandbox_max_attempts: int = Field(default=2)
    default_memory_limit: str = Field(default="2Gi")

    public_base_url: str = Field(default="http://localhost:8000")
    alert_webhook_url: str = Field(default="")
    alert_webhook_path: str = Field(default="/api/v1/webhooks/alert")

    slack_webhook_url: str = Field(default="")
    slack_signing_secret: str = Field(default="")
    smtp_host: str = Field(default="")
    smtp_port: int = Field(default=587)
    smtp_use_ssl: bool = Field(default=False)
    smtp_user: str = Field(default="")
    smtp_password: str = Field(default="")
    smtp_from: str = Field(default="opsflow@example.com")
    smtp_to: str = Field(default="oncall@example.com")
    twilio_account_sid: str = Field(default="")
    twilio_auth_token: str = Field(default="")
    twilio_from: str = Field(default="")
    twilio_to: str = Field(default="")
    pagerduty_routing_key: str = Field(default="")
    notification_timeout_seconds: float = Field(default=10.0)
    twilio_api_base_url: str = Field(default="https://api.twilio.com")
    approval_token_secret: str = Field(default="dev-approval-secret")
    approval_token_ttl_minutes: int = Field(default=120)

    escalation_minutes: str = Field(default="15,30,60")
    escalation_recipients: str = Field(default="manager,senior_manager,cto")

    tenant_api_keys: str = Field(default="")
    auth_dev_mode: bool = Field(default=False)
    dev_tenant_id: str = Field(default="retriva")
    auth_jwt_secret: str = Field(default="opsflow-dev-jwt-secret-change-me-please")
    auth_jwt_algorithm: Literal["HS256", "HS384", "HS512"] = Field(default="HS256")
    auth_token_ttl_minutes: int = Field(default=30)
    auth_refresh_token_ttl_days: int = Field(default=30)
    auth_cookie_name: str = Field(default="opsflow_refresh")
    auth_cookie_secure: bool = Field(default=False)
    auth_cookie_samesite: Literal["lax", "strict", "none"] = Field(default="lax")
    auth_cookie_domain: str = Field(default="")
    auth_password_min_length: int = Field(default=12)
    auth_login_rate_limit_per_minute: int = Field(default=10)
    auth_max_failed_attempts: int = Field(default=5)
    auth_lockout_minutes: int = Field(default=15)
    auth_require_email_verification: bool = Field(default=False)
    auth_email_token_ttl_hours: int = Field(default=24)
    auth_password_reset_ttl_minutes: int = Field(default=30)
    auth_invitation_ttl_hours: int = Field(default=72)
    app_public_url: str = Field(default="http://127.0.0.1:5173")
    profile_update_rate_limit_per_minute: int = Field(default=30, ge=1, le=600)
    # Profile avatar uploads (local disk by default; optional S3-compatible storage)
    avatar_storage_backend: Literal["local", "s3"] = Field(default="local")
    avatar_upload_dir: str = Field(default="uploads/avatars")
    avatar_max_upload_bytes: int = Field(default=1_048_576, ge=1024, le=10_485_760)
    avatar_max_dimension: int = Field(default=2048, ge=64, le=8192)
    avatar_thumbnail_size: int = Field(default=256, ge=32, le=1024)
    avatar_signed_url_ttl_seconds: int = Field(default=3600, ge=60, le=604800)
    avatar_s3_bucket: str = Field(default="")
    avatar_s3_prefix: str = Field(default="avatars")
    avatar_s3_region: str = Field(default="")
    avatar_s3_endpoint_url: str = Field(default="")
    avatar_s3_profile: str = Field(default="")
    email_change_ttl_hours: int = Field(default=24, ge=1, le=168)

    # Project credential encryption (AES-256-GCM). Generate a 32-byte base64 key.
    secrets_encryption_key: str = Field(default="")
    secrets_key_version: str = Field(default="v1")
    aws_validation_timeout_seconds: int = Field(default=15)
    # Public AWS account that tenants grant sts:AssumeRole to.
    opsflow_aws_account_id: str = Field(default="")

    # Phase 3 per-tenant CloudWatch polling
    ingestion_poll_interval_seconds: int = Field(default=60)
    ingestion_initial_lookback_minutes: int = Field(default=10)
    ingestion_max_events_per_poll: int = Field(default=200)
    ingestion_filter_pattern: str = Field(
        default='{ ($.level = "ERROR" || $.level = "CRITICAL" || $.level = "FATAL" || $.level = "EXCEPTION") }'
    )
    ingestion_run_code_fix: bool = Field(default=True)
    ingestion_fix_workers: int = Field(default=2)
    # Local/demo only: use the platform AWS profile when a project has no
    # stored credential. Never enable this in production.
    ingestion_platform_fallback: bool = Field(default=False)
    # Trusted identity for the legacy single-tenant SQS alert queue. These
    # values override tenant_id/service/route fields found in message bodies.
    sqs_alert_tenant_id: str = Field(default="retriva")
    sqs_alert_service: str = Field(default="retriva-api")
    sqs_alert_environment: str = Field(default="")
    sqs_alert_log_group: str = Field(default="")

    demo_tenant_id: str = Field(default="retriva")
    demo_tenant_name: str = Field(default="Retriva")
    demo_service: str = Field(default="retriva-api")
    demo_error_class: str = Field(default="OOMKilled")
    demo_email: str = Field(default="admin@retriva.local")
    demo_approver: str = Field(default="demo-cli")
    cli_approver: str = Field(default="cli-user")

    canary_backend: Literal["simulated", "argo"] = Field(default="simulated")
    canary_steps: str = Field(default="10,25,50,100")
    canary_error_rate_threshold: float = Field(default=0.05)
    canary_p95_threshold_ms: int = Field(default=500)
    prometheus_url: str = Field(default="")
    argo_namespace: str = Field(default="default")
    argo_prometheus_address: str = Field(default="http://prometheus.monitoring:9090")

    otel_enabled: bool = Field(default=False)
    otel_exporter: str = Field(default="memory")
    otel_endpoint: str = Field(default="")
    otel_service_name: str = Field(default="opsflow-ai")
    otel_trace_sample_ratio: float = Field(default=1.0, ge=0.0, le=1.0)

    feedback_horizon_hours: int = Field(default=24)

    evals_path: str = Field(default="evals/dataset.jsonl")

    worker_job_timeout_seconds: int = Field(default=1800)

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @property
    def webhook_alert_url(self) -> str:
        """Full alert webhook URL; explicit override wins over PUBLIC_BASE_URL."""
        if self.alert_webhook_url:
            return self.alert_webhook_url
        return f"{self.public_base_url.rstrip('/')}{self.alert_webhook_path}"

    @model_validator(mode="after")
    def _validate_production_settings(self):
        if self.environment != "production":
            return self

        problems: list[str] = []
        if self.auth_dev_mode:
            problems.append("AUTH_DEV_MODE must be false")
        if self.webhook_secret == "dev-secret-change-me":
            problems.append("WEBHOOK_SECRET must be changed")
        if self.approval_token_secret == "dev-approval-secret":
            problems.append("APPROVAL_TOKEN_SECRET must be changed")
        if self.auth_jwt_secret == "opsflow-dev-jwt-secret-change-me-please":
            problems.append("AUTH_JWT_SECRET must be changed")
        if not self.auth_cookie_secure:
            problems.append("AUTH_COOKIE_SECURE must be true in production")
        if not self.secrets_encryption_key:
            problems.append("SECRETS_ENCRYPTION_KEY must be set")
        if self.ingestion_platform_fallback:
            problems.append("INGESTION_PLATFORM_FALLBACK must be false in production")
        if "opsflow:opsflow@" in self.database_url:
            problems.append("DATABASE_URL must not use default demo credentials")
        if problems:
            raise ValueError("production configuration invalid: " + "; ".join(problems))
        return self

settings = Settings()
