from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, status

from api.auth import Principal, get_principal, require_role
from api.schemas.projects import (
    KillSwitchUpdate,
    ProjectCreate,
    ProjectRead,
    ProjectUpdate,
)
from api.services.projects import (
    create_project,
    delete_project,
    get_project_or_404,
    list_projects,
    project_read,
    set_project_kill_switch,
    update_project,
)
from app.system_settings import GLOBAL_CODE_FIX_KEY, get_bool
from db.session import SessionLocal

router = APIRouter(prefix="/api/v1/projects", tags=["projects"])


@router.get("", response_model=list[ProjectRead])
def projects(
    principal: Principal = Depends(get_principal),
) -> list[ProjectRead]:
    require_role(principal, "viewer", "responder", "approver", "admin")
    with SessionLocal() as session:
        return list_projects(session, principal)


@router.post("", response_model=ProjectRead, status_code=status.HTTP_201_CREATED)
def create_project_endpoint(
    body: ProjectCreate,
    principal: Principal = Depends(get_principal),
) -> ProjectRead:
    require_role(principal, "admin")
    with SessionLocal() as session:
        mapping = create_project(session, principal, body)
        global_enabled = get_bool(
            session,
            GLOBAL_CODE_FIX_KEY,
            True,
            tenant_id=mapping.tenant_id,
        )
        return project_read(mapping, global_enabled=global_enabled)


@router.put("/{mapping_id}", response_model=ProjectRead)
def update_project_endpoint(
    mapping_id: UUID,
    body: ProjectUpdate,
    principal: Principal = Depends(get_principal),
) -> ProjectRead:
    require_role(principal, "admin")
    with SessionLocal() as session:
        mapping = get_project_or_404(session, principal, mapping_id)
        mapping = update_project(session, principal, mapping, body)
        global_enabled = get_bool(
            session,
            GLOBAL_CODE_FIX_KEY,
            True,
            tenant_id=mapping.tenant_id,
        )
        return project_read(mapping, global_enabled=global_enabled)


@router.delete("/{mapping_id}")
def delete_project_endpoint(
    mapping_id: UUID,
    principal: Principal = Depends(get_principal),
) -> dict:
    require_role(principal, "admin")
    with SessionLocal() as session:
        mapping = get_project_or_404(session, principal, mapping_id)
        service = mapping.service
        delete_project(session, principal, mapping)
        return {"status": "deleted", "mapping_id": str(mapping_id), "service": service}


@router.put("/{mapping_id}/kill-switch", response_model=ProjectRead)
def project_kill_switch(
    mapping_id: UUID,
    body: KillSwitchUpdate,
    principal: Principal = Depends(get_principal),
) -> ProjectRead:
    require_role(principal, "admin")
    with SessionLocal() as session:
        mapping = get_project_or_404(session, principal, mapping_id)
        return set_project_kill_switch(session, principal, mapping, body)
