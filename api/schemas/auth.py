from __future__ import annotations

from pydantic import BaseModel, EmailStr, Field

from api.auth import Principal


class SignupRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    display_name: str = Field(min_length=1, max_length=128)
    company_name: str = Field(min_length=1, max_length=128)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class SwitchTenantRequest(BaseModel):
    tenant_id: str = Field(min_length=1, max_length=64)


class AuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    principal: Principal


class LogoutResponse(BaseModel):
    status: str = "logged_out"


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=8, max_length=512)
    password: str = Field(min_length=8, max_length=128)


class VerifyEmailRequest(BaseModel):
    token: str = Field(min_length=8, max_length=512)


class AcceptInvitationRequest(BaseModel):
    token: str = Field(min_length=8, max_length=512)
    password: str = Field(min_length=8, max_length=128)
    display_name: str = Field(default="", max_length=128)


class AuthMessageResponse(BaseModel):
    status: str
    detail: str = ""
    action_url: str | None = None


__all__ = [
    "AcceptInvitationRequest",
    "AuthMessageResponse",
    "AuthResponse",
    "ForgotPasswordRequest",
    "LoginRequest",
    "LogoutResponse",
    "ResetPasswordRequest",
    "SignupRequest",
    "SwitchTenantRequest",
    "VerifyEmailRequest",
]
