from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError

from api.auth import Principal, Role, get_principal
from api.services.workspace import create_workspace
from db.session import SessionLocal

router = APIRouter(prefix="/api/v1/workspaces", tags=["workspaces"])


class WorkspaceCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    description: str | None = Field(default=None, max_length=500)


class WorkspaceRead(BaseModel):
    tenant_id: str
    name: str
    slug: str
    role: Role
    status: str
    description: str | None = None


@router.post("", response_model=WorkspaceRead, status_code=status.HTTP_201_CREATED)
def create_workspace_endpoint(
    body: WorkspaceCreateRequest,
    principal: Principal = Depends(get_principal),
) -> WorkspaceRead:
    if principal.user_id is None:
        raise HTTPException(
            status_code=403,
            detail="This session cannot create workspaces.",
        )
    with SessionLocal() as session:
        try:
            tenant, role = create_workspace(
                session,
                principal,
                name=body.name,
                description=body.description,
            )
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except IntegrityError as exc:
            raise HTTPException(
                status_code=409,
                detail="Could not create the workspace. Please try again.",
            ) from exc
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail="Could not create the workspace.",
            ) from exc

        description = (tenant.settings or {}).get("description")
        return WorkspaceRead(
            tenant_id=tenant.tenant_id,
            name=tenant.name,
            slug=tenant.slug,
            role=role,
            status=tenant.status,
            description=description if isinstance(description, str) else None,
        )


__all__ = ["router"]
