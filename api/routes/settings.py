from __future__ import annotations

from fastapi import APIRouter, Depends

from api.auth import Principal, get_principal, require_role
from api.schemas.projects import KillSwitchState, KillSwitchUpdate
from api.services.projects import kill_switch_state, set_global_kill_switch
from db.session import SessionLocal

router = APIRouter(prefix="/api/v1/settings", tags=["settings"])


@router.get("/kill-switch", response_model=KillSwitchState)
def get_kill_switch(
    principal: Principal = Depends(get_principal),
) -> KillSwitchState:
    require_role(principal, "viewer", "responder", "approver", "admin")
    with SessionLocal() as session:
        return kill_switch_state(session, principal)


@router.put("/kill-switch", response_model=KillSwitchState)
def update_kill_switch(
    body: KillSwitchUpdate,
    principal: Principal = Depends(get_principal),
) -> KillSwitchState:
    require_role(principal, "admin")
    with SessionLocal() as session:
        return set_global_kill_switch(session, principal, body)
