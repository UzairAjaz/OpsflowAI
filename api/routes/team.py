from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select

from api.auth import Principal, get_principal, require_role
from api.schemas.team import (
    InvitationCreate,
    InvitationRead,
    MemberRead,
    MemberRoleUpdate,
)
from api.services import auth as auth_service
from api.services.audit import add_audit
from db.models import Membership
from db.session import SessionLocal

router = APIRouter(prefix="/api/v1/team", tags=["team"])


@router.get("/members", response_model=list[MemberRead])
def members(principal: Principal = Depends(get_principal)) -> list[MemberRead]:
    require_role(principal, "viewer", "responder", "approver", "admin")
    with SessionLocal() as session:
        return [
            MemberRead(**item)
            for item in auth_service.list_members(session, principal.tenant_id)
        ]


@router.get("/invitations", response_model=list[InvitationRead])
def invitations(principal: Principal = Depends(get_principal)) -> list[InvitationRead]:
    require_role(principal, "admin")
    with SessionLocal() as session:
        return [
            InvitationRead(**item)
            for item in auth_service.list_invitations(
                session, principal.tenant_id
            )
        ]


@router.post("/invitations", response_model=InvitationRead)
def invite(
    body: InvitationCreate,
    principal: Principal = Depends(get_principal),
) -> InvitationRead:
    require_role(principal, "admin")
    if body.role == "owner" and principal.role != "owner":
        raise HTTPException(
            status_code=403,
            detail="Only a workspace owner can invite another owner.",
        )
    with SessionLocal() as session:
        try:
            result = auth_service.invite_member(
                session,
                tenant_id=principal.tenant_id,
                email=str(body.email),
                role=body.role,
                invited_by=principal.user_id,
                actor=principal.subject,
            )
        except auth_service.AuthError as error:
            raise HTTPException(status_code=error.status_code, detail=error.detail)
        add_audit(
            session,
            tenant_id=principal.tenant_id,
            action="team.invited",
            actor=principal.subject,
            details={
                "email": result["email"],
                "role": result["role"],
                "email_sent": result["email_sent"],
            },
        )
        session.commit()
        return InvitationRead(**result)


@router.delete("/invitations/{invitation_id}")
def revoke(
    invitation_id: UUID,
    principal: Principal = Depends(get_principal),
) -> dict:
    require_role(principal, "admin")
    with SessionLocal() as session:
        if not auth_service.revoke_invitation(
            session,
            tenant_id=principal.tenant_id,
            invitation_id=invitation_id,
        ):
            raise HTTPException(status_code=404, detail="invitation not found")
        add_audit(
            session,
            tenant_id=principal.tenant_id,
            action="team.invitation_revoked",
            actor=principal.subject,
            details={"invitation_id": str(invitation_id)},
        )
        session.commit()
    return {"status": "revoked", "invitation_id": str(invitation_id)}


@router.put("/members/{user_id}", response_model=MemberRead)
def update_role(
    user_id: UUID,
    body: MemberRoleUpdate,
    principal: Principal = Depends(get_principal),
) -> MemberRead:
    require_role(principal, "admin")
    if body.role == "owner" and principal.role != "owner":
        raise HTTPException(
            status_code=403,
            detail="Only a workspace owner can grant the owner role.",
        )
    with SessionLocal() as session:
        target = session.execute(
            select(Membership).where(
                Membership.tenant_id == principal.tenant_id,
                Membership.user_id == user_id,
            )
        ).scalar_one_or_none()
        if target is None:
            raise HTTPException(status_code=404, detail="member not found")
        if target.role == "owner" and principal.role != "owner":
            raise HTTPException(
                status_code=403,
                detail="Only a workspace owner can change another owner's role.",
            )
        try:
            result = auth_service.update_member_role(
                session,
                tenant_id=principal.tenant_id,
                user_id=user_id,
                role=body.role,
            )
        except auth_service.AuthError as error:
            raise HTTPException(status_code=error.status_code, detail=error.detail)
        add_audit(
            session,
            tenant_id=principal.tenant_id,
            action="team.role_updated",
            actor=principal.subject,
            details={"user_id": str(user_id), "role": body.role},
        )
        session.commit()
        members = auth_service.list_members(session, principal.tenant_id)
        target = next(
            (item for item in members if item["user_id"] == user_id),
            None,
        )
        if target is None:
            raise HTTPException(status_code=404, detail="member not found")
        return MemberRead(**target)


@router.delete("/members/{user_id}")
def remove(
    user_id: UUID,
    principal: Principal = Depends(get_principal),
) -> dict:
    require_role(principal, "admin")
    if principal.user_id == user_id:
        raise HTTPException(
            status_code=409,
            detail="You cannot remove your own workspace membership.",
        )
    with SessionLocal() as session:
        target = session.execute(
            select(Membership).where(
                Membership.tenant_id == principal.tenant_id,
                Membership.user_id == user_id,
            )
        ).scalar_one_or_none()
        if target is None:
            raise HTTPException(status_code=404, detail="member not found")
        if target.role == "owner" and principal.role != "owner":
            raise HTTPException(
                status_code=403,
                detail="Only a workspace owner can remove another owner.",
            )
        try:
            removed = auth_service.remove_member(
                session,
                tenant_id=principal.tenant_id,
                user_id=user_id,
            )
        except auth_service.AuthError as error:
            raise HTTPException(status_code=error.status_code, detail=error.detail)
        if not removed:
            raise HTTPException(status_code=404, detail="member not found")
        add_audit(
            session,
            tenant_id=principal.tenant_id,
            action="team.member_removed",
            actor=principal.subject,
            details={"user_id": str(user_id)},
        )
        session.commit()
    return {"status": "removed", "user_id": str(user_id)}


__all__ = ["router"]
