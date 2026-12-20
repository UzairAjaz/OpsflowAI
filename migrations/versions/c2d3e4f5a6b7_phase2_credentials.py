"""Phase 2: encrypted project credentials.

Revision ID: c2d3e4f5a6b7
Revises: b7f3c1d2e4a5
Create Date: 2026-12-13
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "c2d3e4f5a6b7"
down_revision: Union[str, Sequence[str], None] = "b7f3c1d2e4a5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "project_credentials",
        sa.Column("credential_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("tenant_id", sa.String(length=64), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("provider", sa.String(length=32), nullable=False),
        sa.Column("credential_type", sa.String(length=32), nullable=False),
        sa.Column("encrypted_payload", sa.Text(), nullable=False),
        sa.Column("nonce", sa.String(length=64), nullable=False),
        sa.Column("key_version", sa.String(length=16), nullable=False, server_default="v1"),
        sa.Column(
            "metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("created_by", postgresql.UUID(as_uuid=True)),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("last_validated_at", sa.DateTime(timezone=True)),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.tenant_id"],
            name="project_credentials_tenant_id_fkey",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["repository_mappings.mapping_id"],
            name="project_credentials_project_id_fkey",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.user_id"],
            name="project_credentials_created_by_fkey",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("credential_id"),
        sa.UniqueConstraint(
            "project_id",
            "provider",
            name="uq_project_credentials_project_provider",
        ),
    )
    op.create_index(
        "ix_project_credentials_tenant_id",
        "project_credentials",
        ["tenant_id"],
    )
    op.create_index(
        "ix_project_credentials_project_id",
        "project_credentials",
        ["project_id"],
    )
    op.create_index(
        "ix_project_credentials_tenant_project",
        "project_credentials",
        ["tenant_id", "project_id"],
    )

    op.execute("ALTER TABLE project_credentials ENABLE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY tenant_isolation ON project_credentials
        USING (
            tenant_id = current_setting('app.tenant_id', true)
            OR current_setting('app.is_platform_admin', true) = 'true'
        )
        WITH CHECK (
            tenant_id = current_setting('app.tenant_id', true)
            OR current_setting('app.is_platform_admin', true) = 'true'
        )
        """
    )


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS tenant_isolation ON project_credentials")
    op.execute("ALTER TABLE project_credentials DISABLE ROW LEVEL SECURITY")
    op.drop_index(
        "ix_project_credentials_tenant_project",
        table_name="project_credentials",
    )
    op.drop_index(
        "ix_project_credentials_project_id",
        table_name="project_credentials",
    )
    op.drop_index(
        "ix_project_credentials_tenant_id",
        table_name="project_credentials",
    )
    op.drop_table("project_credentials")
