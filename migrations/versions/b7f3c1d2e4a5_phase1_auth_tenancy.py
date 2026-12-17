"""Phase 1: user auth, memberships, refresh sessions, tenant settings, RLS.

Revision ID: b7f3c1d2e4a5
Revises: e1f2a3b4c5d6
Create Date: 2026-12-13
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "b7f3c1d2e4a5"
down_revision: Union[str, Sequence[str], None] = "e1f2a3b4c5d6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


TENANT_TABLES = (
    "repository_mappings",
    "project_environment_routes",
    "incidents",
    "processed_alerts",
    "audit_logs",
    "rulebooks",
    "rulebook_chunks",
    "execution_logs",
    "fix_outcomes",
    "approval_token_uses",
    "tenant_settings",
)


def upgrade() -> None:
    # --- tenants ---------------------------------------------------------
    op.add_column("tenants", sa.Column("slug", sa.String(length=96), nullable=True))
    op.add_column(
        "tenants",
        sa.Column(
            "status",
            sa.String(length=32),
            nullable=False,
            server_default="active",
        ),
    )
    op.add_column(
        "tenants",
        sa.Column(
            "plan",
            sa.String(length=32),
            nullable=False,
            server_default="free",
        ),
    )
    op.execute("UPDATE tenants SET slug = tenant_id WHERE slug IS NULL")
    op.alter_column("tenants", "slug", existing_type=sa.String(length=96), nullable=False)
    op.drop_constraint("tenants_name_key", "tenants", type_="unique")
    op.create_index("uq_tenants_slug", "tenants", ["slug"], unique=True)

    # --- users -----------------------------------------------------------
    op.add_column("users", sa.Column("password_hash", sa.String(length=255)))
    op.add_column(
        "users",
        sa.Column(
            "is_platform_admin",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )
    op.add_column(
        "users",
        sa.Column("email_verified_at", sa.DateTime(timezone=True)),
    )
    op.add_column("users", sa.Column("last_login_at", sa.DateTime(timezone=True)))
    op.add_column(
        "users",
        sa.Column(
            "failed_login_count",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("0"),
        ),
    )
    op.add_column("users", sa.Column("locked_until", sa.DateTime(timezone=True)))
    op.add_column(
        "users",
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.alter_column(
        "users",
        "role",
        existing_type=sa.String(length=32),
        server_default="admin",
    )
    op.drop_constraint("uq_users_tenant_email", "users", type_="unique")
    op.execute(
        "CREATE UNIQUE INDEX uq_users_email_lower ON users (lower(email))"
    )

    # --- memberships -----------------------------------------------------
    op.create_table(
        "memberships",
        sa.Column("membership_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("tenant_id", sa.String(length=64), nullable=False),
        sa.Column("role", sa.String(length=32), nullable=False, server_default="viewer"),
        sa.Column(
            "status", sa.String(length=32), nullable=False, server_default="active"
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
            ["user_id"], ["users.user_id"], name="memberships_user_id_fkey", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.tenant_id"],
            name="memberships_tenant_id_fkey",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("membership_id"),
        sa.UniqueConstraint(
            "user_id", "tenant_id", name="uq_memberships_user_tenant"
        ),
    )
    op.create_index("ix_memberships_user_id", "memberships", ["user_id"])
    op.create_index("ix_memberships_tenant_id", "memberships", ["tenant_id"])
    op.create_index(
        "ix_memberships_tenant_role", "memberships", ["tenant_id", "role"]
    )

    op.execute(
        """
        INSERT INTO memberships (
            membership_id, user_id, tenant_id, role, status, created_at, updated_at
        )
        SELECT
            gen_random_uuid(),
            user_id,
            tenant_id,
            CASE
                WHEN role IN ('owner', 'viewer', 'responder', 'approver', 'admin')
                    THEN role
                ELSE 'viewer'
            END,
            CASE WHEN is_active THEN 'active' ELSE 'disabled' END,
            created_at,
            now()
        FROM users
        ON CONFLICT (user_id, tenant_id) DO NOTHING
        """
    )

    # --- refresh sessions ------------------------------------------------
    op.create_table(
        "refresh_tokens",
        sa.Column("token_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("tenant_id", sa.String(length=64), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("last_used_at", sa.DateTime(timezone=True)),
        sa.Column("user_agent", sa.String(length=512)),
        sa.Column("ip", sa.String(length=64)),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.user_id"], name="refresh_tokens_user_id_fkey", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.tenant_id"],
            name="refresh_tokens_tenant_id_fkey",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("token_id"),
        sa.UniqueConstraint("token_hash", name="uq_refresh_tokens_hash"),
    )
    op.create_index("ix_refresh_tokens_user_id", "refresh_tokens", ["user_id"])
    op.create_index("ix_refresh_tokens_tenant_id", "refresh_tokens", ["tenant_id"])
    op.create_index("ix_refresh_tokens_expires_at", "refresh_tokens", ["expires_at"])

    # --- tenant settings -------------------------------------------------
    op.create_table(
        "tenant_settings",
        sa.Column("tenant_id", sa.String(length=64), nullable=False),
        sa.Column("key", sa.String(length=128), nullable=False),
        sa.Column(
            "value",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("updated_by", sa.String(length=255)),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.tenant_id"],
            name="tenant_settings_tenant_id_fkey",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "key"),
    )
    op.execute(
        """
        INSERT INTO tenant_settings (tenant_id, key, value, updated_at, updated_by)
        SELECT t.tenant_id, s.key, s.value, s.updated_at, s.updated_by
        FROM tenants t
        CROSS JOIN system_settings s
        ON CONFLICT (tenant_id, key) DO NOTHING
        """
    )

    # --- audit metadata --------------------------------------------------
    op.add_column(
        "audit_logs",
        sa.Column("actor_user_id", postgresql.UUID(as_uuid=True)),
    )
    op.add_column("audit_logs", sa.Column("ip", sa.String(length=64)))
    op.add_column("audit_logs", sa.Column("user_agent", sa.String(length=512)))
    op.create_foreign_key(
        "audit_logs_actor_user_id_fkey",
        "audit_logs",
        "users",
        ["actor_user_id"],
        ["user_id"],
        ondelete="SET NULL",
    )
    op.create_index(
        "ix_audit_logs_actor_user_id", "audit_logs", ["actor_user_id"]
    )

    # --- tenant ids on remaining tables ---------------------------------
    op.add_column(
        "execution_logs",
        sa.Column("tenant_id", sa.String(length=64), nullable=True),
    )
    op.create_index("ix_execution_logs_tenant_id", "execution_logs", ["tenant_id"])
    op.create_foreign_key(
        "execution_logs_tenant_id_fkey",
        "execution_logs",
        "tenants",
        ["tenant_id"],
        ["tenant_id"],
        ondelete="CASCADE",
    )
    op.execute(
        """
        UPDATE execution_logs e
        SET tenant_id = i.tenant_id
        FROM incidents i
        WHERE e.incident_id = i.incident_id AND e.tenant_id IS NULL
        """
    )

    op.execute(
        """
        UPDATE fix_outcomes f
        SET tenant_id = i.tenant_id
        FROM incidents i
        WHERE f.incident_id = i.incident_id AND f.tenant_id IS NULL
        """
    )
    op.create_foreign_key(
        "fix_outcomes_tenant_id_fkey",
        "fix_outcomes",
        "tenants",
        ["tenant_id"],
        ["tenant_id"],
        ondelete="CASCADE",
    )
    op.create_foreign_key(
        "approval_token_uses_tenant_id_fkey",
        "approval_token_uses",
        "tenants",
        ["tenant_id"],
        ["tenant_id"],
        ondelete="CASCADE",
    )

    # --- Row-level security (defense in depth) --------------------------
    # Policies are enabled but not forced. Local development uses the table
    # owner and bypasses RLS; production should connect as a non-owner role.
    policy = """
        CREATE POLICY tenant_isolation ON {table}
        USING (
            tenant_id = current_setting('app.tenant_id', true)
            OR current_setting('app.is_platform_admin', true) = 'true'
        )
        WITH CHECK (
            tenant_id = current_setting('app.tenant_id', true)
            OR current_setting('app.is_platform_admin', true) = 'true'
        )
    """
    for table in TENANT_TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(policy.format(table=table))


def downgrade() -> None:
    for table in TENANT_TABLES:
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {table}")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")

    op.drop_constraint(
        "approval_token_uses_tenant_id_fkey",
        "approval_token_uses",
        type_="foreignkey",
    )
    op.drop_constraint(
        "fix_outcomes_tenant_id_fkey", "fix_outcomes", type_="foreignkey"
    )
    op.drop_constraint(
        "execution_logs_tenant_id_fkey", "execution_logs", type_="foreignkey"
    )
    op.drop_index("ix_execution_logs_tenant_id", table_name="execution_logs")
    op.drop_column("execution_logs", "tenant_id")

    op.drop_index("ix_audit_logs_actor_user_id", table_name="audit_logs")
    op.drop_constraint(
        "audit_logs_actor_user_id_fkey", "audit_logs", type_="foreignkey"
    )
    op.drop_column("audit_logs", "user_agent")
    op.drop_column("audit_logs", "ip")
    op.drop_column("audit_logs", "actor_user_id")

    op.drop_table("tenant_settings")
    op.drop_index("ix_refresh_tokens_expires_at", table_name="refresh_tokens")
    op.drop_index("ix_refresh_tokens_tenant_id", table_name="refresh_tokens")
    op.drop_index("ix_refresh_tokens_user_id", table_name="refresh_tokens")
    op.drop_table("refresh_tokens")
    op.drop_index("ix_memberships_tenant_role", table_name="memberships")
    op.drop_index("ix_memberships_tenant_id", table_name="memberships")
    op.drop_index("ix_memberships_user_id", table_name="memberships")
    op.drop_table("memberships")

    op.drop_index("uq_users_email_lower", table_name="users")
    op.create_unique_constraint(
        "uq_users_tenant_email", "users", ["tenant_id", "email"]
    )
    op.alter_column(
        "users",
        "role",
        existing_type=sa.String(length=32),
        server_default="developer",
    )
    op.drop_column("users", "updated_at")
    op.drop_column("users", "locked_until")
    op.drop_column("users", "failed_login_count")
    op.drop_column("users", "last_login_at")
    op.drop_column("users", "email_verified_at")
    op.drop_column("users", "is_platform_admin")
    op.drop_column("users", "password_hash")

    op.drop_index("uq_tenants_slug", table_name="tenants")
    op.create_unique_constraint("tenants_name_key", "tenants", ["name"])
    op.drop_column("tenants", "plan")
    op.drop_column("tenants", "status")
    op.drop_column("tenants", "slug")
