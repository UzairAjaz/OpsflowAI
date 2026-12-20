from __future__ import annotations

import re
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, SecretStr, field_validator, model_validator

_ROLE_ARN_RE = re.compile(
    r"^arn:aws[a-zA-Z-]*:iam::\d{12}:role/[A-Za-z0-9+=,.@_/-]+$"
)
_ACCESS_KEY_RE = re.compile(r"^[A-Z0-9]{16,128}$")


class AwsCredentialInput(BaseModel):
    auth_type: Literal["role_arn", "access_key"]
    region: str = Field(min_length=2, max_length=32)
    role_arn: str | None = Field(default=None, max_length=2048)
    external_id: str | None = Field(default=None, min_length=8, max_length=256)
    access_key_id: str | None = Field(default=None, max_length=256)
    secret_access_key: SecretStr | None = Field(default=None, max_length=256)
    log_groups: list[str] = Field(min_length=1, max_length=20)

    @field_validator("region")
    @classmethod
    def _region_is_valid(cls, value: str) -> str:
        cleaned = value.strip()
        if not re.match(r"^[a-z]{2}(-gov)?-[a-z]+-\d$", cleaned):
            raise ValueError("region must look like us-east-1")
        return cleaned

    @field_validator("log_groups")
    @classmethod
    def _log_groups_are_valid(cls, values: list[str]) -> list[str]:
        cleaned: list[str] = []
        for value in values:
            group = value.strip()
            if not group:
                continue
            if len(group) > 512:
                raise ValueError("log group names must be 512 characters or fewer")
            if group not in cleaned:
                cleaned.append(group)
        if not cleaned:
            raise ValueError("at least one CloudWatch log group is required")
        return cleaned

    @model_validator(mode="after")
    def _validate_auth_fields(self) -> "AwsCredentialInput":
        if self.auth_type == "role_arn":
            if not self.role_arn or not _ROLE_ARN_RE.match(self.role_arn.strip()):
                raise ValueError("a valid IAM role ARN is required")
            if not self.external_id:
                raise ValueError("an ExternalId is required for role assumption")
        else:
            if not self.access_key_id or not _ACCESS_KEY_RE.match(
                self.access_key_id.strip().upper()
            ):
                raise ValueError("a valid AWS access key ID is required")
            if not self.secret_access_key or len(
                self.secret_access_key.get_secret_value()
            ) < 16:
                raise ValueError("a valid AWS secret access key is required")
        return self


class AwsSetupInfo(BaseModel):
    opsflow_account_id: str | None = None
    role_auth_preferred: bool = True
    validation_timeout_seconds: int


class AwsValidationResult(BaseModel):
    account_id: str
    arn: str
    region: str
    auth_type: Literal["role_arn", "access_key"]
    log_groups: list[str]
    validated_at: datetime


class AwsCredentialSummary(BaseModel):
    provider: str = "aws"
    credential_type: str
    region: str
    account_id: str | None = None
    arn: str | None = None
    log_groups: list[str] = Field(default_factory=list)
    status: str = "validated"
    last4: str | None = None
    last_validated_at: datetime | None = None
    updated_at: datetime | None = None


class CredentialDeleteResponse(BaseModel):
    status: str = "deleted"


__all__ = [
    "AwsCredentialInput",
    "AwsCredentialSummary",
    "AwsSetupInfo",
    "AwsValidationResult",
    "CredentialDeleteResponse",
]
