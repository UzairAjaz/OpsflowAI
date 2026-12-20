from __future__ import annotations

import base64
import json
import os
import uuid
from datetime import datetime, timezone
from typing import Any

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.schemas.credentials import (
    AwsCredentialInput,
    AwsCredentialSummary,
    AwsValidationResult,
)
from api.services.audit import add_audit
from app.config import settings
from db.models import ProjectCredential

_PROVIDER = "aws"


class CredentialError(RuntimeError):
    def __init__(self, detail: str, status_code: int = 400) -> None:
        super().__init__(detail)
        self.detail = detail
        self.status_code = status_code


def _get_key() -> bytes:
    raw = (settings.secrets_encryption_key or "").strip()
    if not raw:
        raise CredentialError(
            "SECRETS_ENCRYPTION_KEY is not configured on the server.",
            500,
        )
    try:
        key = base64.b64decode(raw)
    except Exception as exc:
        raise CredentialError("SECRETS_ENCRYPTION_KEY is not valid base64.", 500) from exc
    if len(key) != 32:
        raise CredentialError(
            "SECRETS_ENCRYPTION_KEY must decode to 32 bytes for AES-256-GCM.",
            500,
        )
    return key


def _aad(tenant_id: str, project_id: uuid.UUID, provider: str = _PROVIDER) -> bytes:
    return f"{tenant_id}:{project_id}:{provider}".encode("utf-8")


def encrypt_payload(
    payload: dict[str, Any],
    *,
    tenant_id: str,
    project_id: uuid.UUID,
    provider: str = _PROVIDER,
) -> tuple[str, str]:
    key = _get_key()
    nonce = os.urandom(12)
    cleartext = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    ciphertext = AESGCM(key).encrypt(nonce, cleartext, _aad(tenant_id, project_id, provider))
    return (
        base64.b64encode(ciphertext).decode("ascii"),
        base64.b64encode(nonce).decode("ascii"),
    )


def decrypt_payload(
    encrypted_payload: str,
    nonce: str,
    *,
    tenant_id: str,
    project_id: uuid.UUID,
    provider: str = _PROVIDER,
) -> dict[str, Any]:
    key = _get_key()
    try:
        cleartext = AESGCM(key).decrypt(
            base64.b64decode(nonce),
            base64.b64decode(encrypted_payload),
            _aad(tenant_id, project_id, provider),
        )
    except Exception as exc:
        raise CredentialError("Stored credentials could not be decrypted.", 500) from exc
    return json.loads(cleartext.decode("utf-8"))


def _session_from_parts(
    *,
    auth_type: str,
    region: str,
    role_arn: str | None = None,
    external_id: str | None = None,
    access_key_id: str | None = None,
    secret_access_key: str | None = None,
):
    config = Config(
        connect_timeout=settings.aws_validation_timeout_seconds,
        read_timeout=settings.aws_validation_timeout_seconds,
        retries={"max_attempts": 1},
    )
    if auth_type == "role_arn":
        platform_session = boto3.Session(
            profile_name=settings.aws_profile or None,
            region_name=region,
        )
        sts = platform_session.client("sts", config=config)
        try:
            response = sts.assume_role(
                RoleArn=str(role_arn).strip(),
                RoleSessionName=f"opsflow-{uuid.uuid4().hex[:12]}",
                ExternalId=external_id,
                DurationSeconds=900,
            )
        except (ClientError, BotoCoreError) as exc:
            raise CredentialError(
                "Could not assume the IAM role. Check the role ARN, trust policy, "
                "and ExternalId.",
                400,
            ) from exc
        credentials = response["Credentials"]
        return boto3.Session(
            aws_access_key_id=credentials["AccessKeyId"],
            aws_secret_access_key=credentials["SecretAccessKey"],
            aws_session_token=credentials["SessionToken"],
            region_name=region,
        )

    return boto3.Session(
        aws_access_key_id=str(access_key_id).strip(),
        aws_secret_access_key=secret_access_key,
        region_name=region,
    )


def _aws_session(payload: AwsCredentialInput):
    return _session_from_parts(
        auth_type=payload.auth_type,
        region=payload.region,
        role_arn=payload.role_arn,
        external_id=payload.external_id,
        access_key_id=payload.access_key_id,
        secret_access_key=(
            payload.secret_access_key.get_secret_value()
            if payload.secret_access_key
            else None
        ),
    )


def aws_session_for_project(
    session: Session,
    *,
    tenant_id: str,
    project_id: uuid.UUID,
):
    """Build an AWS session from encrypted project credentials.

    Returns ``None`` when the project has no stored credentials. Callers must
    decide explicitly whether a platform fallback is permitted; verification
    always fails closed instead of using a platform profile.
    """
    row = get_aws_credential(session, tenant_id=tenant_id, project_id=project_id)
    if row is None:
        return None
    payload = decrypt_payload(
        row.encrypted_payload,
        row.nonce,
        tenant_id=tenant_id,
        project_id=project_id,
    )
    return _session_from_parts(
        auth_type=str(payload.get("auth_type") or ""),
        region=str(payload.get("region") or (row.credential_metadata or {}).get("region") or ""),
        role_arn=payload.get("role_arn"),
        external_id=payload.get("external_id"),
        access_key_id=payload.get("access_key_id"),
        secret_access_key=payload.get("secret_access_key"),
    )


def validate_aws_credentials(payload: AwsCredentialInput) -> AwsValidationResult:
    session = _aws_session(payload)
    config = Config(
        connect_timeout=settings.aws_validation_timeout_seconds,
        read_timeout=settings.aws_validation_timeout_seconds,
        retries={"max_attempts": 1},
    )
    try:
        identity = session.client("sts", config=config).get_caller_identity()
        logs = session.client("logs", config=config)
        for group in payload.log_groups:
            response = logs.describe_log_groups(
                logGroupNamePrefix=group,
                limit=50,
            )
            names = {
                item.get("logGroupName", "")
                for item in response.get("logGroups", [])
            }
            if group not in names:
                raise CredentialError(
                    f"CloudWatch log group not found or not accessible: {group}",
                    400,
                )
    except CredentialError:
        raise
    except (ClientError, BotoCoreError) as exc:
        raise CredentialError(
            "AWS rejected the credentials or the required log permissions. "
            "Check STS, logs:DescribeLogGroups, and the region.",
            400,
        ) from exc

    return AwsValidationResult(
        account_id=str(identity.get("Account", "")),
        arn=str(identity.get("Arn", "")),
        region=payload.region,
        auth_type=payload.auth_type,
        log_groups=payload.log_groups,
        validated_at=datetime.now(timezone.utc),
    )


def _summary(row: ProjectCredential) -> AwsCredentialSummary:
    metadata = row.credential_metadata or {}
    return AwsCredentialSummary(
        provider=row.provider,
        credential_type=row.credential_type,
        region=str(metadata.get("region") or ""),
        account_id=metadata.get("account_id"),
        arn=metadata.get("arn"),
        log_groups=list(metadata.get("log_groups") or []),
        status=str(metadata.get("status") or "configured"),
        last4=metadata.get("last4"),
        last_validated_at=row.last_validated_at,
        updated_at=row.updated_at,
    )


def get_aws_credential(
    session: Session,
    *,
    tenant_id: str,
    project_id: uuid.UUID,
) -> ProjectCredential | None:
    return session.execute(
        select(ProjectCredential).where(
            ProjectCredential.tenant_id == tenant_id,
            ProjectCredential.project_id == project_id,
            ProjectCredential.provider == _PROVIDER,
        )
    ).scalar_one_or_none()


def get_aws_credential_summary(
    session: Session,
    *,
    tenant_id: str,
    project_id: uuid.UUID,
) -> AwsCredentialSummary | None:
    row = get_aws_credential(session, tenant_id=tenant_id, project_id=project_id)
    return _summary(row) if row is not None else None


def save_aws_credential(
    session: Session,
    *,
    tenant_id: str,
    project_id: uuid.UUID,
    payload: AwsCredentialInput,
    actor: str,
    actor_user_id: uuid.UUID | None,
) -> AwsCredentialSummary:
    validation = validate_aws_credentials(payload)

    secret_payload: dict[str, Any] = {
        "auth_type": payload.auth_type,
        "region": payload.region,
    }
    if payload.auth_type == "role_arn":
        secret_payload["role_arn"] = str(payload.role_arn).strip()
        secret_payload["external_id"] = payload.external_id
    else:
        secret_payload["access_key_id"] = str(payload.access_key_id).strip()
        secret_payload["secret_access_key"] = (
            payload.secret_access_key.get_secret_value()
            if payload.secret_access_key
            else ""
        )

    encrypted, nonce = encrypt_payload(
        secret_payload,
        tenant_id=tenant_id,
        project_id=project_id,
    )
    metadata = {
        "auth_type": payload.auth_type,
        "region": payload.region,
        "account_id": validation.account_id,
        "arn": validation.arn,
        "log_groups": payload.log_groups,
        "last4": (
            str(payload.access_key_id)[-4:]
            if payload.auth_type == "access_key" and payload.access_key_id
            else None
        ),
        "status": "validated",
    }

    row = get_aws_credential(session, tenant_id=tenant_id, project_id=project_id)
    if row is None:
        row = ProjectCredential(
            tenant_id=tenant_id,
            project_id=project_id,
            provider=_PROVIDER,
            credential_type=payload.auth_type,
            encrypted_payload=encrypted,
            nonce=nonce,
            key_version=settings.secrets_key_version,
            credential_metadata=metadata,
            created_by=actor_user_id,
            last_validated_at=validation.validated_at,
        )
        session.add(row)
    else:
        row.credential_type = payload.auth_type
        row.encrypted_payload = encrypted
        row.nonce = nonce
        row.key_version = settings.secrets_key_version
        row.credential_metadata = metadata
        row.last_validated_at = validation.validated_at

    add_audit(
        session,
        tenant_id=tenant_id,
        action="project.credentials_saved",
        actor=actor,
        details={
            "project_id": str(project_id),
            "provider": _PROVIDER,
            "credential_type": payload.auth_type,
            "region": payload.region,
            "account_id": validation.account_id,
        },
    )
    session.commit()
    session.refresh(row)
    return _summary(row)


def delete_aws_credential(
    session: Session,
    *,
    tenant_id: str,
    project_id: uuid.UUID,
    actor: str,
) -> bool:
    row = get_aws_credential(session, tenant_id=tenant_id, project_id=project_id)
    if row is None:
        return False
    session.delete(row)
    add_audit(
        session,
        tenant_id=tenant_id,
        action="project.credentials_deleted",
        actor=actor,
        details={"project_id": str(project_id), "provider": _PROVIDER},
    )
    session.commit()
    return True


__all__ = [
    "CredentialError",
    "aws_session_for_project",
    "decrypt_payload",
    "delete_aws_credential",
    "encrypt_payload",
    "get_aws_credential",
    "get_aws_credential_summary",
    "save_aws_credential",
    "validate_aws_credentials",
]
