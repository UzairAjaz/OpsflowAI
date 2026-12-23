from __future__ import annotations

from fastapi import APIRouter, Depends

from api.auth import Principal, get_principal, require_role
from api.schemas.profile import UserProfileRead, UserProfileUpdate
from api.services.profile import get_profile, update_profile
from db.session import SessionLocal

router = APIRouter(prefix="/api/v1/users", tags=["users"])

_ALL_ROLES = ("viewer", "responder", "approver", "admin")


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


__all__ = ["router"]
