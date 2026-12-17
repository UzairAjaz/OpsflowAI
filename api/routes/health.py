from __future__ import annotations

from fastapi import APIRouter, Depends

from api.auth import Principal, get_principal, require_role
from api.schemas.health import HealthResponse
from api.services.health import get_health

router = APIRouter(prefix="/api/v1/health", tags=["health"])


@router.get("/integrations", response_model=HealthResponse)
def integrations(
    principal: Principal = Depends(get_principal),
) -> HealthResponse:
    require_role(principal, "viewer", "responder", "approver", "admin")
    return get_health()
