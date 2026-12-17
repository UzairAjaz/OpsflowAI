from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException

from api.auth import Principal, get_principal, require_role
from api.schemas.credentials import (
    AwsCredentialInput,
    AwsCredentialSummary,
    AwsSetupInfo,
    AwsValidationResult,
    CredentialDeleteResponse,
)
from api.services import credentials as credential_service
from api.services.projects import get_project_or_404
from app.config import settings
from db.session import SessionLocal

router = APIRouter(prefix="/api/v1", tags=["credentials"])


def _credential_error(error: credential_service.CredentialError) -> None:
    raise HTTPException(status_code=error.status_code, detail=error.detail)


@router.get("/credentials/aws/setup", response_model=AwsSetupInfo)
def aws_setup_info(
    principal: Principal = Depends(get_principal),
) -> AwsSetupInfo:
    require_role(principal, "owner", "admin")
    return AwsSetupInfo(
        opsflow_account_id=settings.opsflow_aws_account_id or None,
        validation_timeout_seconds=settings.aws_validation_timeout_seconds,
    )


@router.post("/credentials/aws/validate", response_model=AwsValidationResult)
def validate_aws_credentials(
    body: AwsCredentialInput,
    principal: Principal = Depends(get_principal),
) -> AwsValidationResult:
    require_role(principal, "admin")
    try:
        return credential_service.validate_aws_credentials(body)
    except credential_service.CredentialError as error:
        _credential_error(error)


@router.get(
    "/projects/{mapping_id}/credentials",
    response_model=AwsCredentialSummary | None,
)
def get_project_credentials(
    mapping_id: UUID,
    principal: Principal = Depends(get_principal),
) -> AwsCredentialSummary | None:
    require_role(principal, "viewer", "responder", "approver", "admin")
    with SessionLocal() as session:
        mapping = get_project_or_404(session, principal, mapping_id)
        return credential_service.get_aws_credential_summary(
            session,
            tenant_id=mapping.tenant_id,
            project_id=mapping.mapping_id,
        )


@router.put(
    "/projects/{mapping_id}/credentials/aws",
    response_model=AwsCredentialSummary,
)
def save_project_aws_credentials(
    mapping_id: UUID,
    body: AwsCredentialInput,
    principal: Principal = Depends(get_principal),
) -> AwsCredentialSummary:
    require_role(principal, "admin")
    with SessionLocal() as session:
        mapping = get_project_or_404(session, principal, mapping_id)
        try:
            return credential_service.save_aws_credential(
                session,
                tenant_id=mapping.tenant_id,
                project_id=mapping.mapping_id,
                payload=body,
                actor=principal.subject,
                actor_user_id=principal.user_id,
            )
        except credential_service.CredentialError as error:
            _credential_error(error)


@router.delete(
    "/projects/{mapping_id}/credentials/aws",
    response_model=CredentialDeleteResponse,
)
def delete_project_aws_credentials(
    mapping_id: UUID,
    principal: Principal = Depends(get_principal),
) -> CredentialDeleteResponse:
    require_role(principal, "admin")
    with SessionLocal() as session:
        mapping = get_project_or_404(session, principal, mapping_id)
        deleted = credential_service.delete_aws_credential(
            session,
            tenant_id=mapping.tenant_id,
            project_id=mapping.mapping_id,
            actor=principal.subject,
        )
        if not deleted:
            raise HTTPException(status_code=404, detail="credentials not found")
    return CredentialDeleteResponse()


__all__ = ["router"]
