"""Add institutional memory tables, vector index, and RLS.

Revision ID: e9f0a1b2c3d4
Revises: d8e9f0a1b2c3
Create Date: 2026-12-23
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql

revision: str = "e9f0a1b2c3d4"
down_revision: Union[str, Sequence[str], None] = "d8e9f0a1b2c3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

APP_ROLE = "opsflow_app_user"
RLS_TABLES = ("memory_entries", "memory_links", "memory_retrievals")
POLICY_PREDICATE = """
    (
        tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')
        OR tenant_id = NULLIF(current_setting('app.tenant_id', true), '')
        OR current_setting('app.is_platform_admin', true) = 'true'
    )
"""


def _jsonb():
    return sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    op.create_table(
        "memory_entries",
        sa.Column("memory_id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            sa.String(64),
            sa.ForeignKey("tenants.tenant_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "mapping_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("repository_mappings.mapping_id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("service", sa.String(128), nullable=True),
        sa.Column("source_type", sa.String(32), nullable=False),
        sa.Column("source_id", sa.String(128), nullable=False),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column(
            "metadata",
            _jsonb(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("embedding", Vector(768), nullable=True),
        sa.Column("embedding_model", sa.String(128), nullable=True),
        sa.Column(
            "outcome_score", sa.Float(), nullable=False, server_default=sa.text("0")
        ),
        sa.Column(
            "status", sa.String(16), nullable=False, server_default=sa.text("'active'")
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.UniqueConstraint(
            "tenant_id",
            "source_type",
            "source_id",
            name="uq_memory_entries_tenant_source",
        ),
    )
    op.create_index("ix_memory_entries_tenant_id", "memory_entries", ["tenant_id"])
    op.create_index("ix_memory_entries_mapping_id", "memory_entries", ["mapping_id"])
    op.create_index("ix_memory_entries_service", "memory_entries", ["service"])
    op.create_index("ix_memory_entries_source_type", "memory_entries", ["source_type"])
    op.create_index(
        "ix_memory_entries_tenant_mapping_type_status",
        "memory_entries",
        ["tenant_id", "mapping_id", "source_type", "status"],
    )
    op.create_index(
        "ix_memory_entries_tenant_content_hash",
        "memory_entries",
        ["tenant_id", "content_hash"],
    )
    op.create_index(
        "ix_memory_entries_embedding_hnsw",
        "memory_entries",
        ["embedding"],
        postgresql_using="hnsw",
        postgresql_with={"m": 16, "ef_construction": 64},
        postgresql_ops={"embedding": "vector_cosine_ops"},
    )

    op.create_table(
        "memory_links",
        sa.Column("link_id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            sa.String(64),
            sa.ForeignKey("tenants.tenant_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "memory_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("memory_entries.memory_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("target_type", sa.String(32), nullable=False),
        sa.Column("target_id", sa.String(128), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.UniqueConstraint(
            "memory_id",
            "target_type",
            "target_id",
            name="uq_memory_links_memory_target",
        ),
    )
    op.create_index("ix_memory_links_tenant_id", "memory_links", ["tenant_id"])
    op.create_index("ix_memory_links_memory_id", "memory_links", ["memory_id"])
    op.create_index(
        "ix_memory_links_tenant_target",
        "memory_links",
        ["tenant_id", "target_type", "target_id"],
    )

    op.create_table(
        "memory_retrievals",
        sa.Column("retrieval_id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            sa.String(64),
            sa.ForeignKey("tenants.tenant_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "mapping_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("repository_mappings.mapping_id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("service", sa.String(128), nullable=True),
        sa.Column("target_type", sa.String(32), nullable=False),
        sa.Column("target_id", sa.String(128), nullable=False),
        sa.Column("query", sa.Text(), nullable=False),
        sa.Column(
            "memory_ids",
            _jsonb(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "used_in_prompt",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column(
            "shadow_mode",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index("ix_memory_retrievals_tenant_id", "memory_retrievals", ["tenant_id"])
    op.create_index("ix_memory_retrievals_mapping_id", "memory_retrievals", ["mapping_id"])
    op.create_index(
        "ix_memory_retrievals_tenant_target",
        "memory_retrievals",
        ["tenant_id", "target_type", "target_id"],
    )
    op.create_index(
        "ix_memory_retrievals_tenant_created_at",
        "memory_retrievals",
        ["tenant_id", "created_at"],
    )

    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{APP_ROLE}') THEN
                GRANT SELECT, INSERT, UPDATE, DELETE
                    ON memory_entries, memory_links, memory_retrievals
                    TO {APP_ROLE};
            END IF;
        END
        $$;
        """
    )
    for table in RLS_TABLES:
        op.execute(f'ALTER TABLE "{table}" ENABLE ROW LEVEL SECURITY')
        op.execute(f'ALTER TABLE "{table}" FORCE ROW LEVEL SECURITY')
        op.execute(f'DROP POLICY IF EXISTS tenant_isolation ON "{table}"')
        op.execute(
            f"""
            CREATE POLICY tenant_isolation ON "{table}"
            FOR ALL
            USING ({POLICY_PREDICATE})
            WITH CHECK ({POLICY_PREDICATE})
            """
        )


def downgrade() -> None:
    for table in RLS_TABLES:
        op.execute(f'DROP POLICY IF EXISTS tenant_isolation ON "{table}"')
        op.execute(f'ALTER TABLE "{table}" NO FORCE ROW LEVEL SECURITY')
        op.execute(f'ALTER TABLE "{table}" DISABLE ROW LEVEL SECURITY')
    op.drop_table("memory_retrievals")
    op.drop_table("memory_links")
    op.drop_table("memory_entries")
