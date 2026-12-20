"""Add proactive repository health tables, RLS, and project settings.

Revision ID: d8e9f0a1b2c3
Revises: c7d8e9f0a1b2
Create Date: 2026-12-20
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "d8e9f0a1b2c3"
down_revision: Union[str, Sequence[str], None] = "c7d8e9f0a1b2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

APP_ROLE = "opsflow_app_user"
RLS_TABLES = ("health_scans", "health_findings", "health_llm_cache")
POLICY_PREDICATE = """
    (
        tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')
        OR tenant_id = NULLIF(current_setting('app.tenant_id', true), '')
        OR current_setting('app.is_platform_admin', true) = 'true'
    )
"""


def _jsonb(default: str = "'{}'::jsonb"):
    return sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    op.add_column(
        "repository_mappings",
        sa.Column(
            "health_scan_enabled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )
    op.add_column(
        "repository_mappings",
        sa.Column(
            "health_auto_fix_enabled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )
    op.add_column(
        "repository_mappings",
        sa.Column("health_excluded_paths", sa.Text(), nullable=True),
    )
    op.add_column(
        "repository_mappings",
        sa.Column(
            "health_severity_threshold",
            sa.String(16),
            nullable=False,
            server_default=sa.text("'low'"),
        ),
    )
    op.add_column(
        "repository_mappings",
        sa.Column(
            "health_scan_interval_minutes",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("1440"),
        ),
    )
    op.add_column(
        "repository_mappings",
        sa.Column("last_health_scan_at", sa.DateTime(timezone=True), nullable=True),
    )

    op.create_table(
        "health_scans",
        sa.Column("scan_id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            sa.String(64),
            sa.ForeignKey("tenants.tenant_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "mapping_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("repository_mappings.mapping_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "trigger", sa.String(32), nullable=False, server_default=sa.text("'manual'")
        ),
        sa.Column(
            "status", sa.String(32), nullable=False, server_default=sa.text("'queued'")
        ),
        sa.Column("requested_by", sa.String(255), nullable=True),
        sa.Column(
            "requested_agents",
            _jsonb(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "use_llm",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column(
            "base_branch", sa.String(255), nullable=False, server_default=sa.text("'main'")
        ),
        sa.Column("base_commit_sha", sa.String(40), nullable=True),
        sa.Column("scanner_version", sa.String(32), nullable=True),
        sa.Column("model_name", sa.String(128), nullable=True),
        sa.Column(
            "stats",
            _jsonb(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column(
            "processing_lock",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column("processing_lock_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index("ix_health_scans_tenant_id", "health_scans", ["tenant_id"])
    op.create_index("ix_health_scans_mapping_id", "health_scans", ["mapping_id"])
    op.create_index(
        "ix_health_scans_tenant_created_at", "health_scans", ["tenant_id", "created_at"]
    )
    op.create_index(
        "ix_health_scans_mapping_status", "health_scans", ["mapping_id", "status"]
    )

    op.create_table(
        "health_findings",
        sa.Column("finding_id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            sa.String(64),
            sa.ForeignKey("tenants.tenant_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "mapping_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("repository_mappings.mapping_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "last_scan_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("health_scans.scan_id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column(
            "agent",
            sa.String(64),
            nullable=False,
            server_default=sa.text("'repository_health'"),
        ),
        sa.Column("rule_id", sa.String(96), nullable=False),
        sa.Column("category", sa.String(32), nullable=False),
        sa.Column("severity", sa.String(16), nullable=False, server_default=sa.text("'low'")),
        sa.Column("confidence", sa.Float(), nullable=False, server_default=sa.text("1.0")),
        sa.Column(
            "status", sa.String(32), nullable=False, server_default=sa.text("'open'")
        ),
        sa.Column(
            "source",
            sa.String(32),
            nullable=False,
            server_default=sa.text("'deterministic'"),
        ),
        sa.Column(
            "auto_fixable",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column("file_path", sa.String(512), nullable=False),
        sa.Column("line_start", sa.Integer(), nullable=True),
        sa.Column("line_end", sa.Integer(), nullable=True),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column(
            "evidence",
            _jsonb(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("suggested_fix", sa.Text(), nullable=True),
        sa.Column("branch_name", sa.String(255), nullable=True),
        sa.Column("pr_number", sa.Integer(), nullable=True),
        sa.Column("pr_url", sa.String(512), nullable=True),
        sa.Column("pr_state", sa.String(32), nullable=True),
        sa.Column("fix_commit_sha", sa.String(40), nullable=True),
        sa.Column("ci_status", sa.String(32), nullable=True),
        sa.Column("fix_status", sa.String(32), nullable=True),
        sa.Column("fix_error", sa.Text(), nullable=True),
        sa.Column("decision_reason", sa.Text(), nullable=True),
        sa.Column(
            "feedback",
            _jsonb(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "first_seen_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "last_seen_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("ignored_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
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
            "mapping_id", "fingerprint", name="uq_health_findings_mapping_fingerprint"
        ),
    )
    op.create_index("ix_health_findings_tenant_id", "health_findings", ["tenant_id"])
    op.create_index("ix_health_findings_mapping_id", "health_findings", ["mapping_id"])
    op.create_index(
        "ix_health_findings_last_scan_id", "health_findings", ["last_scan_id"]
    )
    op.create_index(
        "ix_health_findings_tenant_status", "health_findings", ["tenant_id", "status"]
    )
    op.create_index(
        "ix_health_findings_mapping_severity",
        "health_findings",
        ["mapping_id", "severity"],
    )

    op.create_table(
        "health_llm_cache",
        sa.Column("cache_key", sa.String(128), primary_key=True),
        sa.Column(
            "tenant_id",
            sa.String(64),
            sa.ForeignKey("tenants.tenant_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "mapping_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("repository_mappings.mapping_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("model", sa.String(128), nullable=False),
        sa.Column("prompt_version", sa.String(32), nullable=False),
        sa.Column("file_blob_sha", sa.String(64), nullable=False),
        sa.Column(
            "findings",
            _jsonb(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index("ix_health_llm_cache_tenant_id", "health_llm_cache", ["tenant_id"])
    op.create_index("ix_health_llm_cache_mapping_id", "health_llm_cache", ["mapping_id"])

    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{APP_ROLE}') THEN
                GRANT SELECT, INSERT, UPDATE, DELETE
                    ON health_scans, health_findings, health_llm_cache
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
    op.drop_table("health_llm_cache")
    op.drop_table("health_findings")
    op.drop_table("health_scans")
    op.drop_column("repository_mappings", "last_health_scan_at")
    op.drop_column("repository_mappings", "health_scan_interval_minutes")
    op.drop_column("repository_mappings", "health_severity_threshold")
    op.drop_column("repository_mappings", "health_excluded_paths")
    op.drop_column("repository_mappings", "health_auto_fix_enabled")
    op.drop_column("repository_mappings", "health_scan_enabled")
