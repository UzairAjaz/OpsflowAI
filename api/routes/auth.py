from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status

from api.auth import Principal, get_principal
from api.schemas.auth import (
    AcceptInvitationRequest,
    AuthMessageResponse,
    AuthResponse,
    ForgotPasswordRequest,
    LoginRequest,
    LogoutResponse,
    ResetPasswordRequest,
    SignupRequest,
    SwitchTenantRequest,
    VerifyEmailRequest,
)
from api.schemas.profile import VerifyEmailChangeRequest
from api.services import auth as auth_service
from api.services.profile import verify_email_change
from app.config import settings
from db.models import User
from db.session import SessionLocal

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


def _request_meta(request: Request) -> tuple[str | None, str | None]:
    user_agent = request.headers.get("user-agent")
    forwarded = request.headers.get("x-forwarded-for")
    ip = forwarded.split(",")[0].strip() if forwarded else None
    if ip is None and request.client is not None:
        ip = request.client.host
    return user_agent, ip


def _auth_response(
    response: Response,
    *,
    principal: Principal,
    access: str,
    refresh_token: str,
) -> AuthResponse:
    auth_service.set_refresh_cookie(response, refresh_token)
    return AuthResponse(
        access_token=access,
        expires_in=settings.auth_token_ttl_minutes * 60,
        principal=principal,
    )


def _raise_auth_error(error: auth_service.AuthError) -> None:
    raise HTTPException(status_code=error.status_code, detail=error.detail)


@router.post(
    "/signup",
    response_model=AuthResponse,
    status_code=status.HTTP_201_CREATED,
)
def signup(
    body: SignupRequest,
    request: Request,
    response: Response,
) -> AuthResponse:
    user_agent, ip = _request_meta(request)
    try:
        with SessionLocal() as session:
            principal, access, refresh_token, _ = auth_service.signup(
                session,
                email=str(body.email),
                password=body.password,
                display_name=body.display_name,
                company_name=body.company_name,
                user_agent=user_agent,
                ip=ip,
            )
    except auth_service.AuthError as error:
        _raise_auth_error(error)
    return _auth_response(
        response,
        principal=principal,
        access=access,
        refresh_token=refresh_token,
    )


@router.post("/login", response_model=AuthResponse)
def login(
    body: LoginRequest,
    request: Request,
    response: Response,
) -> AuthResponse:
    user_agent, ip = _request_meta(request)
    try:
        auth_service.check_login_rate_limit(email=str(body.email), ip=ip)
        with SessionLocal() as session:
            principal, access, refresh_token, _ = auth_service.login(
                session,
                email=str(body.email),
                password=body.password,
                user_agent=user_agent,
                ip=ip,
            )
    except auth_service.AuthError as error:
        _raise_auth_error(error)
    return _auth_response(
        response,
        principal=principal,
        access=access,
        refresh_token=refresh_token,
    )


@router.post("/refresh", response_model=AuthResponse)
def refresh(
    request: Request,
    response: Response,
) -> AuthResponse:
    raw_token = request.cookies.get(settings.auth_cookie_name)
    if not raw_token:
        raise HTTPException(status_code=401, detail="missing refresh session")
    user_agent, ip = _request_meta(request)
    try:
        with SessionLocal() as session:
            principal, access, refresh_token, _ = auth_service.refresh(
                session,
                raw_refresh_token=raw_token,
                user_agent=user_agent,
                ip=ip,
            )
    except auth_service.AuthError as error:
        auth_service.clear_refresh_cookie(response)
        _raise_auth_error(error)
    return _auth_response(
        response,
        principal=principal,
        access=access,
        refresh_token=refresh_token,
    )


@router.post("/logout", response_model=LogoutResponse)
def logout(request: Request, response: Response) -> LogoutResponse:
    raw_token = request.cookies.get(settings.auth_cookie_name)
    if raw_token:
        try:
            with SessionLocal() as session:
                auth_service.logout(session, raw_refresh_token=raw_token)
        except Exception:
            # Logout must always clear the browser session.
            pass
    auth_service.clear_refresh_cookie(response)
    return LogoutResponse()


@router.get("/me", response_model=Principal)
def me(principal: Principal = Depends(get_principal)) -> Principal:
    if principal.user_id is None:
        return principal
    with SessionLocal() as session:
        fresh = auth_service.load_principal(session, principal.user_id)
    if fresh is None:
        raise HTTPException(status_code=401, detail="account is no longer active")
    return fresh


@router.post("/forgot-password", response_model=AuthMessageResponse)
def forgot_password(body: ForgotPasswordRequest) -> AuthMessageResponse:
    with SessionLocal() as session:
        action_url, _sent = auth_service.request_password_reset(
            session,
            email=str(body.email),
        )
    return AuthMessageResponse(
        status="ok",
        detail="If an account exists for this email, a reset link has been sent.",
        action_url=action_url if settings.environment == "local" else None,
    )


@router.post("/reset-password", response_model=AuthMessageResponse)
def reset_password(body: ResetPasswordRequest) -> AuthMessageResponse:
    try:
        with SessionLocal() as session:
            auth_service.reset_password(
                session,
                raw_token=body.token,
                password=body.password,
            )
    except auth_service.AuthError as error:
        _raise_auth_error(error)
    return AuthMessageResponse(
        status="ok",
        detail="Password updated. Sign in with your new password.",
    )


@router.post("/verify-email", response_model=AuthMessageResponse)
def verify_email(body: VerifyEmailRequest) -> AuthMessageResponse:
    try:
        with SessionLocal() as session:
            auth_service.verify_email(session, raw_token=body.token)
    except auth_service.AuthError as error:
        _raise_auth_error(error)
    return AuthMessageResponse(status="ok", detail="Email verified.")


@router.post("/verify-email-change", response_model=AuthMessageResponse)
def verify_email_change_endpoint(
    body: VerifyEmailChangeRequest,
) -> AuthMessageResponse:
    with SessionLocal() as session:
        new_email = verify_email_change(session, raw_token=body.token)
    return AuthMessageResponse(
        status="ok",
        detail=f"Email updated to {new_email}. Sign in with your new email.",
    )


@router.post("/resend-verification", response_model=AuthMessageResponse)
def resend_verification(
    principal: Principal = Depends(get_principal),
) -> AuthMessageResponse:
    if principal.user_id is None:
        raise HTTPException(status_code=400, detail="This session cannot verify email.")
    with SessionLocal() as session:
        user = session.get(User, principal.user_id)
        if user is None:
            raise HTTPException(status_code=404, detail="account not found")
        if user.email_verified_at is not None:
            return AuthMessageResponse(
                status="ok",
                detail="This email is already verified.",
            )
        action_url = auth_service.create_email_verification(session, user=user)
    return AuthMessageResponse(
        status="ok",
        detail="Verification email sent.",
        action_url=action_url if settings.environment == "local" else None,
    )


@router.post("/accept-invitation", response_model=AuthResponse)
def accept_invitation(
    body: AcceptInvitationRequest,
    request: Request,
    response: Response,
) -> AuthResponse:
    user_agent, ip = _request_meta(request)
    try:
        with SessionLocal() as session:
            principal, access, refresh_token, _ = (
                auth_service.accept_invitation(
                    session,
                    raw_token=body.token,
                    password=body.password,
                    display_name=body.display_name,
                    user_agent=user_agent,
                    ip=ip,
                )
            )
    except auth_service.AuthError as error:
        _raise_auth_error(error)
    return _auth_response(
        response,
        principal=principal,
        access=access,
        refresh_token=refresh_token,
    )


@router.post("/switch-tenant", response_model=AuthResponse)
def switch_tenant(
    body: SwitchTenantRequest,
    request: Request,
    response: Response,
    principal: Principal = Depends(get_principal),
) -> AuthResponse:
    user_agent, ip = _request_meta(request)
    try:
        with SessionLocal() as session:
            updated, access, refresh_token, _ = auth_service.switch_tenant(
                session,
                principal=principal,
                tenant_id=body.tenant_id,
                user_agent=user_agent,
                ip=ip,
            )
    except auth_service.AuthError as error:
        _raise_auth_error(error)
    return _auth_response(
        response,
        principal=updated,
        access=access,
        refresh_token=refresh_token,
    )


__all__ = ["router"]
