"""Enforce PostgreSQL RLS with a non-owner application role.

Revision ID: a0b1c2d3e4f5
Revises: f9a1b2c3d4e5
Create Date: 2026-12-16
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "a0b1c2d3e4f5"
down_revision: Union[str, Sequence[str], None] = "f9a1b2c3d4e5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

APP_ROLE = "opsflow_app_user"
APP_ROLE_PASSWORD = "opsflow_app_user"

# Existing phase-1 RLS tables plus the remaining tenant-scoped tables
# (memberships, refresh_tokens, users, tenants).
RLS_TABLES = (
    "approval_token_uses",
    "audit_logs",
    "execution_logs",
    "fix_outcomes",
    "incidents",
    "ingestion_cursors",
    "invitations",
    "memberships",
    "processed_alerts",
    "project_credentials",
    "project_environment_routes",
    "refresh_tokens",
    "repository_mappings",
    "rulebook_chunks",
    "rulebooks",
    "tenant_settings",
    "tenants",
    "users",
)

PREVIOUS_RLS_TABLES = (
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

POLICY_PREDICATE = """
    (
        tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')
        OR tenant_id = NULLIF(current_setting('app.tenant_id', true), '')
        OR current_setting('app.is_platform_admin', true) = 'true'
    )
"""

OLD_POLICY_PREDICATE = """
    (
        tenant_id = current_setting('app.tenant_id', true)
        OR current_setting('app.is_platform_admin', true) = 'true'
    )
"""


def upgrade() -> None:
    op.execute(
        f"""
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{APP_ROLE}') THEN
                CREATE ROLE {APP_ROLE}
                    LOGIN PASSWORD '{APP_ROLE_PASSWORD}'
                    NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS NOREPLICATION;
            ELSE
                ALTER ROLE {APP_ROLE}
                    WITH LOGIN PASSWORD '{APP_ROLE_PASSWORD}'
                    NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS NOREPLICATION;
            END IF;
        END
        $$;
        """
    )
    op.execute(
        f"DO $$ BEGIN EXECUTE format('GRANT CONNECT ON DATABASE %I TO {APP_ROLE}', current_database()); END $$;"
    )
    op.execute(f"GRANT USAGE ON SCHEMA public TO {APP_ROLE}")
    op.execute(
        f"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {APP_ROLE}"
    )
    op.execute(
        f"GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {APP_ROLE}"
    )
    op.execute(
        f"ALTER DEFAULT PRIVILEGES IN SCHEMA public "
        f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {APP_ROLE}"
    )
    op.execute(
        f"ALTER DEFAULT PRIVILEGES IN SCHEMA public "
        f"GRANT USAGE, SELECT ON SEQUENCES TO {APP_ROLE}"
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
        if table in PREVIOUS_RLS_TABLES:
            op.execute(
                f"""
                CREATE POLICY tenant_isolation ON "{table}"
                FOR ALL
                USING ({OLD_POLICY_PREDICATE})
                WITH CHECK ({OLD_POLICY_PREDICATE})
                """
            )
        else:
            op.execute(f'ALTER TABLE "{table}" DISABLE ROW LEVEL SECURITY')

    op.execute(
        f"REVOKE ALL PRIVILEGES ON ALL TABLES IN SCHEMA public FROM {APP_ROLE}"
    )
    op.execute(
        f"REVOKE ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public FROM {APP_ROLE}"
    )
    op.execute(f"REVOKE USAGE ON SCHEMA public FROM {APP_ROLE}")
    op.execute(
        f"DO $$ BEGIN EXECUTE format('REVOKE CONNECT ON DATABASE %I FROM {APP_ROLE}', current_database()); END $$;"
    )
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{APP_ROLE}') THEN
                DROP ROLE {APP_ROLE};
            END IF;
        END
        $$;
        """
    )
