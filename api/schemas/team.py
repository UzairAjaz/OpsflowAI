from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field

TeamRole = Literal["owner", "admin", "approver", "responder", "viewer"]


class MemberRead(BaseModel):
    user_id: UUID
    email: str
    display_name: str | None = None
    role: TeamRole
    status: str
    last_login_at: datetime | None = None
    joined_at: datetime


class InvitationCreate(BaseModel):
    email: EmailStr
    role: TeamRole = "viewer"


class InvitationRead(BaseModel):
    invitation_id: UUID
    email: str
    role: TeamRole
    expires_at: datetime
    created_at: datetime
    invite_url: str | None = None
    email_sent: bool = False
    email_detail: str = ""


class MemberRoleUpdate(BaseModel):
    role: TeamRole


__all__ = [
    "InvitationCreate",
    "InvitationRead",
    "MemberRead",
    "MemberRoleUpdate",
    "TeamRole",
]
