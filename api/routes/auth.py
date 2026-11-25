from __future__ import annotations

from fastapi import APIRouter, Depends

from api.auth import Principal, get_principal, require_role

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


@router.get("/me", response_model=Principal)
def me(principal: Principal = Depends(get_principal)) -> Principal:
    require_role(principal, "viewer", "responder", "approver", "admin")
    return principal
