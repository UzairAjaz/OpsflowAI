from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator


def compute_code_alert_dedupe_key(
    *,
    tenant_id: str,
    service: str,
    commit_sha: str,
    error_class: str,
    file: str,
    line: int,
    message: str,
) -> str:
    """Tenant-scoped, server-derived dedupe identity for code alerts."""
    identity = "|".join(
        [
            (tenant_id or "").strip(),
            (service or "").strip(),
            commit_sha or "",
            error_class or "",
            file or "",
            str(line or 0),
            message or "",
        ]
    )
    return hashlib.sha256(identity.encode("utf-8")).hexdigest()


def compute_code_alert_fingerprint(
    *, service: str, error_class: str, file: str, line: int
) -> str:
    return f"{service or ''}|{error_class or ''}|{file or ''}|{int(line or 0)}"


class CodeAlertMessage(BaseModel):
    """Contract produced by the CloudWatch -> Lambda -> SQS pipeline."""

    model_config = ConfigDict(extra="ignore")

    schema_version: str = "1.0"
    source: str = "cloudwatch"
    tenant_id: str = "retriva"
    service: str
    environment: str = "local"
    log_group: str = ""
    log_stream: str = ""
    event_id: str = ""
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    commit_sha: str = ""
    level: str = "ERROR"
    status_code: int = 0
    error_class: str = ""
    message: str = ""
    stack_trace: str = ""
    file: str = ""
    line: int = 0
    trace_id: str = ""
    request_id: str = ""
    fingerprint: str = ""
    dedupe_key: str = ""
    source_format: str = "json"
    raw_log: str = ""
    analysis_only: bool = False

    @model_validator(mode="after")
    def _fill_derived_fields(self) -> "CodeAlertMessage":
        if not self.fingerprint:
            self.fingerprint = compute_code_alert_fingerprint(
                service=self.service,
                error_class=self.error_class,
                file=self.file,
                line=self.line,
            )
        # Never trust a caller-supplied dedupe key; always derive it from the
        # resolved (trusted) tenant/service and error fields.
        self.dedupe_key = compute_code_alert_dedupe_key(
            tenant_id=self.tenant_id,
            service=self.service,
            commit_sha=self.commit_sha,
            error_class=self.error_class,
            file=self.file,
            line=self.line,
            message=self.message,
        )
        return self

    def with_trusted_identity(
        self,
        *,
        tenant_id: str | None = None,
        service: str | None = None,
        environment: str | None = None,
        log_group: str | None = None,
    ) -> "CodeAlertMessage":
        """Return a copy with trusted routing identity and recomputed keys."""
        updates: dict[str, Any] = {}
        if tenant_id is not None and tenant_id.strip():
            updates["tenant_id"] = tenant_id.strip()
        if service is not None and service.strip():
            updates["service"] = service.strip()
        if environment is not None and environment.strip():
            updates["environment"] = environment.strip()
        if log_group is not None and log_group.strip():
            updates["log_group"] = log_group.strip()
        if not updates:
            return self
        data = self.model_dump()
        data.update(updates)
        data["fingerprint"] = ""
        data["dedupe_key"] = ""
        return CodeAlertMessage.model_validate(data)

    @property
    def severity(self) -> str:
        level = self.level.upper()
        if level in {"CRITICAL", "FATAL"}:
            return "critical"
        if level in {"ERROR", "EXCEPTION"}:
            return "high"
        return "info"

    def as_dict(self) -> dict[str, Any]:
        return self.model_dump(mode="json")
