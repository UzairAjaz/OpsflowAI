"""Add UI support: project settings, validation results, system settings.

Revision ID: d1e2f3a4b5c6
Revises: c9d0e1f2a3b4
Create Date: 2026-11-26
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "d1e2f3a4b5c6"
down_revision: Union[str, Sequence[str], None] = "c9d0e1f2a3b4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "repository_mappings",
        sa.Column("test_command", sa.Text(), nullable=True),
    )
    op.add_column(
        "repository_mappings",
        sa.Column(
            "code_fix_enabled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
    )

    op.add_column(
        "incidents",
        sa.Column(
            "validation_result",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
    )

    op.create_table(
        "system_settings",
        sa.Column("key", sa.String(length=128), primary_key=True),
        sa.Column(
            "value",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("updated_by", sa.String(length=255), nullable=True),
    )

    op.create_index(
        "ix_incidents_tenant_created_at",
        "incidents",
        ["tenant_id", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_incidents_status_created_at",
        "incidents",
        ["status", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_incidents_service_created_at",
        "incidents",
        ["service", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_processed_alerts_incident_id",
        "processed_alerts",
        ["incident_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_processed_alerts_incident_id", table_name="processed_alerts")
    op.drop_index("ix_incidents_service_created_at", table_name="incidents")
    op.drop_index("ix_incidents_status_created_at", table_name="incidents")
    op.drop_index("ix_incidents_tenant_created_at", table_name="incidents")
    op.drop_table("system_settings")
    op.drop_column("incidents", "validation_result")
    op.drop_column("repository_mappings", "code_fix_enabled")
    op.drop_column("repository_mappings", "test_command")
