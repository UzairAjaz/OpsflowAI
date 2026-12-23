from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse, RedirectResponse
from starlette.concurrency import run_in_threadpool

from api.auth import Principal, get_principal, require_role
from api.schemas.auth import AuthResponse
from api.schemas.profile import (
    EmailChangeRequest,
    EmailChangeResponse,
    PasswordChangeRequest,
    UserProfileRead,
    UserProfileUpdate,
    VerifyEmailChangeRequest,
)
from api.services import auth as auth_service
from api.services.avatar_storage import (
    AvatarStorageError,
    local_avatar_path,
    s3_download_redirect,
    verify_signed_avatar,
)
from api.services.profile import (
    cancel_email_change,
    get_profile,
    remove_avatar,
    request_email_change,
    update_profile,
    upload_avatar,
    verify_email_change,
)
from app.config import settings
from db.session import SessionLocal
from db.tenant_context import set_tenant_context
from observability.logging import get_logger

log = get_logger(stage="api.users")

router = APIRouter(prefix="/api/v1/users", tags=["users"])

_ALL_ROLES = ("viewer", "responder", "approver", "admin")


def _request_meta(request: Request) -> tuple[str | None, str | None]:
    user_agent = request.headers.get("user-agent")
    forwarded = request.headers.get("x-forwarded-for")
    ip = forwarded.split(",")[0].strip() if forwarded else None
    if ip is None and request.client is not None:
        ip = request.client.host
    return user_agent, ip


@router.get("/me", response_model=UserProfileRead)
def read_my_profile(
    principal: Principal = Depends(get_principal),
) -> UserProfileRead:
    require_role(principal, *_ALL_ROLES)
    with SessionLocal() as session:
        return get_profile(session, principal)


@router.patch("/me", response_model=UserProfileRead)
def update_my_profile(
    body: UserProfileUpdate,
    principal: Principal = Depends(get_principal),
) -> UserProfileRead:
    require_role(principal, *_ALL_ROLES)
    with SessionLocal() as session:
        return update_profile(session, principal, body)


@router.post("/me/avatar", response_model=UserProfileRead)
async def upload_my_avatar(
    request: Request,
    principal: Principal = Depends(get_principal),
) -> UserProfileRead:
    require_role(principal, *_ALL_ROLES)
    data = await request.body()
    content_type = request.headers.get("content-type")

    def _upload() -> UserProfileRead:
        set_tenant_context(
            principal.tenant_id if principal.tenant_id != "*" else None,
            platform_admin=principal.is_platform_admin or principal.tenant_id == "*",
        )
        with SessionLocal() as session:
            return upload_avatar(session, principal, data, content_type)

    return await run_in_threadpool(_upload)


@router.delete("/me/avatar", response_model=UserProfileRead)
def remove_my_avatar(
    principal: Principal = Depends(get_principal),
) -> UserProfileRead:
    require_role(principal, *_ALL_ROLES)
    with SessionLocal() as session:
        return remove_avatar(session, principal)


@router.get("/avatars/{key:path}")
def get_avatar_image(
    key: str,
    expires: int = Query(...),
    signature: str = Query(...),
) -> Response:
    if not verify_signed_avatar(key, expires=expires, signature=signature):
        raise HTTPException(status_code=403, detail="invalid or expired avatar URL")
    if settings.avatar_storage_backend == "s3":
        try:
            return RedirectResponse(s3_download_redirect(key), status_code=302)
        except AvatarStorageError as exc:
            raise HTTPException(status_code=503, detail="avatar storage unavailable") from exc
    path = local_avatar_path(key)
    if path is None:
        raise HTTPException(status_code=404, detail="avatar not found")
    return FileResponse(
        path,
        media_type="image/png",
        headers={
            "Cache-Control": "private, max-age=300",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post("/me/email", response_model=EmailChangeResponse)
def request_my_email_change(
    body: EmailChangeRequest,
    principal: Principal = Depends(get_principal),
) -> EmailChangeResponse:
    require_role(principal, *_ALL_ROLES)
    with SessionLocal() as session:
        return request_email_change(session, principal, body)


@router.delete("/me/email", response_model=UserProfileRead)
def cancel_my_email_change(
    principal: Principal = Depends(get_principal),
) -> UserProfileRead:
    require_role(principal, *_ALL_ROLES)
    with SessionLocal() as session:
        return cancel_email_change(session, principal)


@router.post("/me/password", response_model=AuthResponse)
def change_my_password(
    body: PasswordChangeRequest,
    request: Request,
    response: Response,
    principal: Principal = Depends(get_principal),
) -> AuthResponse:
    require_role(principal, *_ALL_ROLES)
    user_agent, ip = _request_meta(request)
    try:
        with SessionLocal() as session:
            updated, access, refresh_token, _ = auth_service.change_password(
                session,
                principal=principal,
                current_password=body.current_password,
                new_password=body.new_password,
                user_agent=user_agent,
                ip=ip,
            )
    except auth_service.AuthError as error:
        raise HTTPException(status_code=error.status_code, detail=error.detail) from error
    auth_service.set_refresh_cookie(response, refresh_token)
    return AuthResponse(
        access_token=access,
        expires_in=settings.auth_token_ttl_minutes * 60,
        principal=updated,
    )


__all__ = ["router"]
