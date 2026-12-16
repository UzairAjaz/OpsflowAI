"""Add environment routing, project fallback policy, and incident routing snapshots.

Revision ID: a4d9c2e7f1b3
Revises: e7c1a9b2d3f4
Create Date: 2026-12-04
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "a4d9c2e7f1b3"
down_revision: Union[str, Sequence[str], None] = "e7c1a9b2d3f4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "project_environment_routes",
        sa.Column(
            "route_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
        ),
        sa.Column(
            "mapping_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
        ),
        sa.Column("tenant_id", sa.String(length=64), nullable=False),
        sa.Column("environment", sa.String(length=64), nullable=True),
        sa.Column("source_log_group", sa.String(length=512), nullable=False),
        sa.Column(
            "target_branch",
            sa.String(length=255),
            nullable=False,
            server_default="main",
        ),
        sa.Column(
            "enabled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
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
        sa.ForeignKeyConstraint(
            ["mapping_id"],
            ["repository_mappings.mapping_id"],
            name="fk_project_environment_routes_mapping_id",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("route_id"),
        sa.UniqueConstraint(
            "mapping_id",
            "source_log_group",
            name="uq_project_routes_mapping_log_group",
        ),
    )
    op.create_index(
        "ix_project_environment_routes_mapping_id",
        "project_environment_routes",
        ["mapping_id"],
    )
    op.create_index(
        "ix_project_environment_routes_tenant_id",
        "project_environment_routes",
        ["tenant_id"],
    )
    op.create_index(
        "ix_project_environment_routes_tenant_log_group",
        "project_environment_routes",
        ["tenant_id", "source_log_group"],
    )

    op.add_column(
        "repository_mappings",
        sa.Column(
            "routing_fallback",
            sa.String(length=32),
            nullable=False,
            server_default="project_branch",
        ),
    )
    op.create_check_constraint(
        "ck_repository_mappings_routing_fallback",
        "repository_mappings",
        "routing_fallback IN ('project_branch', 'manual_review', 'analysis_only')",
    )

    op.add_column(
        "incidents",
        sa.Column("resolved_target_branch", sa.String(length=255), nullable=True),
    )
    op.add_column(
        "incidents",
        sa.Column("route_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.add_column(
        "incidents",
        sa.Column("routing_source", sa.String(length=32), nullable=True),
    )
    op.create_check_constraint(
        "ck_incidents_routing_source",
        "incidents",
        "routing_source IS NULL OR routing_source IN "
        "('exact_match', 'environment_match', 'fallback', 'unmapped')",
    )


def downgrade() -> None:
    op.drop_constraint("ck_incidents_routing_source", "incidents", type_="check")
    op.drop_column("incidents", "routing_source")
    op.drop_column("incidents", "route_id")
    op.drop_column("incidents", "resolved_target_branch")

    op.drop_constraint(
        "ck_repository_mappings_routing_fallback",
        "repository_mappings",
        type_="check",
    )
    op.drop_column("repository_mappings", "routing_fallback")

    op.drop_index(
        "ix_project_environment_routes_tenant_log_group",
        table_name="project_environment_routes",
    )
    op.drop_index(
        "ix_project_environment_routes_tenant_id",
        table_name="project_environment_routes",
    )
    op.drop_index(
        "ix_project_environment_routes_mapping_id",
        table_name="project_environment_routes",
    )
    op.drop_table("project_environment_routes")
