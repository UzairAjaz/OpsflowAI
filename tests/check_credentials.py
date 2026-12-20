from __future__ import annotations

import uuid
from datetime import datetime, timezone
from unittest.mock import patch

from pydantic import SecretStr

from api.schemas.credentials import AwsCredentialInput, AwsValidationResult
from api.services.credentials import (
    decrypt_payload,
    delete_aws_credential,
    get_aws_credential,
    get_aws_credential_summary,
    save_aws_credential,
)
from db.models import RepositoryMapping, Tenant
from db.session import SessionLocal


def main() -> None:
    tenant_id = f"credential-test-{uuid.uuid4().hex[:8]}"
    service = f"credential-project-{uuid.uuid4().hex[:8]}"
    project_id = uuid.uuid4()
    validation = AwsValidationResult(
        account_id="123456789012",
        arn="arn:aws:iam::123456789012:user/test",
        region="us-east-1",
        auth_type="access_key",
        log_groups=["/test/opsflow"],
        validated_at=datetime.now(timezone.utc),
    )

    with SessionLocal() as session:
        try:
            session.add(
                Tenant(
                    tenant_id=tenant_id,
                    name=f"Credential Test {tenant_id}",
                    slug=tenant_id,
                )
            )
            session.flush()
            mapping = RepositoryMapping(
                mapping_id=project_id,
                tenant_id=tenant_id,
                service=service,
                repo_full_name="UzairAjaz/Retriva-AI",
                target_branch="main",
            )
            session.add(mapping)
            session.commit()

            payload = AwsCredentialInput(
                auth_type="access_key",
                region="us-east-1",
                access_key_id="AKIA1234567890ABCDEF",
                secret_access_key=SecretStr("super-secret-access-key-value"),
                log_groups=["/test/opsflow"],
            )
            with patch(
                "api.services.credentials.validate_aws_credentials",
                return_value=validation,
            ):
                summary = save_aws_credential(
                    session,
                    tenant_id=tenant_id,
                    project_id=project_id,
                    payload=payload,
                    actor="credential-test",
                    actor_user_id=None,
                )

            assert summary.account_id == "123456789012"
            assert summary.last4 == "CDEF"
            assert summary.log_groups == ["/test/opsflow"]

            row = get_aws_credential(
                session, tenant_id=tenant_id, project_id=project_id
            )
            assert row is not None
            assert "super-secret-access-key-value" not in row.encrypted_payload
            assert "AKIA1234567890ABCDEF" not in row.encrypted_payload

            decrypted = decrypt_payload(
                row.encrypted_payload,
                row.nonce,
                tenant_id=tenant_id,
                project_id=project_id,
            )
            assert decrypted["access_key_id"] == "AKIA1234567890ABCDEF"
            assert decrypted["secret_access_key"] == "super-secret-access-key-value"

            summary2 = get_aws_credential_summary(
                session, tenant_id=tenant_id, project_id=project_id
            )
            assert summary2 is not None
            assert "secret" not in summary2.model_dump()

            assert delete_aws_credential(
                session,
                tenant_id=tenant_id,
                project_id=project_id,
                actor="credential-test",
            )
            assert (
                get_aws_credential(
                    session, tenant_id=tenant_id, project_id=project_id
                )
                is None
            )
            print("[ok] encrypted credential storage and redaction checks passed")
        finally:
            session.rollback()
            tenant = session.get(Tenant, tenant_id)
            if tenant is not None:
                session.delete(tenant)
                session.commit()


if __name__ == "__main__":
    main()
