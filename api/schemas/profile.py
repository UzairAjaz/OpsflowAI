from __future__ import annotations

import re
from datetime import datetime
from typing import Any
from urllib.parse import urlsplit
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from api.auth import MembershipSummary, Role

_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")
_WHITESPACE = re.compile(r"\s+")


class UserProfileRead(BaseModel):
    user_id: UUID
    tenant_id: str
    email: EmailStr
    display_name: str | None = None
    avatar_url: str | None = None
    role: Role
    is_platform_admin: bool = False
    memberships: list[MembershipSummary] = Field(default_factory=list)
    created_at: datetime | None = None


class UserProfileUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    display_name: str | None = Field(default=None, max_length=128)
    avatar_url: str | None = Field(default=None, max_length=512)

    @field_validator("display_name")
    @classmethod
    def _clean_display_name(cls, value: str | None) -> str | None:
        if value is None:
            raise ValueError("display_name cannot be null")
        if _CONTROL_CHARS.search(value):
            raise ValueError("display_name cannot contain control characters")
        cleaned = _WHITESPACE.sub(" ", value).strip()
        if not cleaned:
            raise ValueError("display_name cannot be empty")
        if len(cleaned) > 128:
            raise ValueError("display_name must be 128 characters or fewer")
        if "<" in cleaned or ">" in cleaned:
            raise ValueError("display_name cannot contain angle brackets")
        return cleaned

    @field_validator("avatar_url")
    @classmethod
    def _clean_avatar_url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if _CONTROL_CHARS.search(value):
            raise ValueError("avatar_url cannot contain control characters")
        cleaned = value.strip()
        if not cleaned:
            return None
        if len(cleaned) > 512:
            raise ValueError("avatar_url must be 512 characters or fewer")
        parsed = urlsplit(cleaned)
        if parsed.scheme.lower() != "https":
            raise ValueError("avatar_url must use https://")
        if not parsed.hostname:
            raise ValueError("avatar_url must include a hostname")
        if parsed.username is not None or parsed.password is not None:
            raise ValueError("avatar_url cannot include embedded credentials")
        if any(char.isspace() for char in cleaned):
            raise ValueError("avatar_url cannot contain whitespace")
        return cleaned

    @model_validator(mode="after")
    def _require_at_least_one_field(self) -> "UserProfileUpdate":
        if not self.model_fields_set:
            raise ValueError("at least one profile field is required")
        return self


__all__ = ["UserProfileRead", "UserProfileUpdate"]
