from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from api.auth import Principal, get_principal, require_role
from api.services.workspace import delete_workspace, export_workspace
from db.session import SessionLocal

router = APIRouter(prefix="/api/v1/workspace", tags=["workspace"])


class WorkspaceDeleteRequest(BaseModel):
    confirmation: str = Field(min_length=1, max_length=128)


@router.get("/export")
def export(
    principal: Principal = Depends(get_principal),
) -> dict:
    require_role(principal, "owner", "admin")
    with SessionLocal() as session:
        try:
            return export_workspace(session, principal)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc))


@router.delete("")
def delete(
    body: WorkspaceDeleteRequest,
    principal: Principal = Depends(get_principal),
) -> dict:
    require_role(principal, "owner")
    with SessionLocal() as session:
        try:
            delete_workspace(
                session,
                principal,
                confirmation=body.confirmation,
            )
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc))
    return {"status": "deleted"}


__all__ = ["router"]
