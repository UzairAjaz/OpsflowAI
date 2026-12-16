"""Phase 3: per-tenant CloudWatch polling and ingestion cursors.

Revision ID: d3e4f5a6b7c8
Revises: c2d3e4f5a6b7
Create Date: 2026-12-13
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "d3e4f5a6b7c8"
down_revision: Union[str, Sequence[str], None] = "c2d3e4f5a6b7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "repository_mappings",
        sa.Column("github_installation_id", sa.BigInteger(), nullable=True),
    )
    op.add_column(
        "repository_mappings",
        sa.Column(
            "ingestion_mode",
            sa.String(length=32),
            nullable=False,
            server_default="cloudwatch_poll",
        ),
    )
    op.add_column(
        "repository_mappings",
        sa.Column(
            "ingestion_status",
            sa.String(length=32),
            nullable=False,
            server_default="pending",
        ),
    )
    op.add_column(
        "repository_mappings",
        sa.Column("ingestion_last_error", sa.Text(), nullable=True),
    )
    op.add_column(
        "repository_mappings",
        sa.Column("last_ingested_at", sa.DateTime(timezone=True), nullable=True),
    )
    # Existing projects used the single-account Lambda/SQS path. New projects
    # default to the per-tenant polling mode.
    op.execute(
        "UPDATE repository_mappings SET ingestion_mode = 'legacy_sqs', "
        "ingestion_status = 'legacy'"
    )

    op.create_table(
        "ingestion_cursors",
        sa.Column("route_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("tenant_id", sa.String(length=64), nullable=False),
        sa.Column("last_event_timestamp", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_event_id", sa.String(length=128), nullable=True),
        sa.Column("last_polled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(
            ["route_id"],
            ["project_environment_routes.route_id"],
            name="ingestion_cursors_route_id_fkey",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.tenant_id"],
            name="ingestion_cursors_tenant_id_fkey",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("route_id"),
    )
    op.create_index("ix_ingestion_cursors_tenant_id", "ingestion_cursors", ["tenant_id"])

    op.execute("ALTER TABLE ingestion_cursors ENABLE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY tenant_isolation ON ingestion_cursors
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
    op.execute("DROP POLICY IF EXISTS tenant_isolation ON ingestion_cursors")
    op.execute("ALTER TABLE ingestion_cursors DISABLE ROW LEVEL SECURITY")
    op.drop_index("ix_ingestion_cursors_tenant_id", table_name="ingestion_cursors")
    op.drop_table("ingestion_cursors")

    op.drop_column("repository_mappings", "last_ingested_at")
    op.drop_column("repository_mappings", "ingestion_last_error")
    op.drop_column("repository_mappings", "ingestion_status")
    op.drop_column("repository_mappings", "ingestion_mode")
    op.drop_column("repository_mappings", "github_installation_id")
