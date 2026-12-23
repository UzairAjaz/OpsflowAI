from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, select, text
from sqlalchemy.engine import make_url

from api.auth import Principal, create_access_token, get_principal
from app.config import settings
from db.models import (
    AuditLog,
    Incident,
    Membership,
    ProcessedAlert,
    RepositoryMapping,
    Tenant,
    TenantSetting,
    User,
)
from db.session import SessionLocal, engine
from db.tenant_context import get_tenant_context

APP_ROLE = "opsflow_app_user"
APP_PASSWORD = "opsflow_app_user"
RLS_TABLES = (
    "approval_token_uses",
    "audit_logs",
    "execution_logs",
    "fix_outcomes",
    "health_findings",
    "health_llm_cache",
    "health_scans",
    "incidents",
    "ingestion_cursors",
    "invitations",
    "memberships",
    "memory_entries",
    "memory_links",
    "memory_retrievals",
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


def _app_engine():
    url = make_url(settings.database_url).set(
        username=APP_ROLE, password=APP_PASSWORD
    )
    return create_engine(url, future=True)


def _cleanup(tenant_ids: list[str], emails: list[str]) -> None:
    with SessionLocal() as session:
        for tenant_id in tenant_ids:
            session.execute(
                delete(ProcessedAlert).where(ProcessedAlert.tenant_id == tenant_id)
            )
            session.execute(delete(AuditLog).where(AuditLog.tenant_id == tenant_id))
            session.execute(delete(Incident).where(Incident.tenant_id == tenant_id))
            session.execute(
                delete(TenantSetting).where(TenantSetting.tenant_id == tenant_id)
            )
            session.execute(
                delete(RepositoryMapping).where(
                    RepositoryMapping.tenant_id == tenant_id
                )
            )
            session.execute(
                delete(Membership).where(Membership.tenant_id == tenant_id)
            )
            session.execute(delete(Tenant).where(Tenant.tenant_id == tenant_id))
        for email in emails:
            user = session.execute(
                select(User).where(User.email == email)
            ).scalar_one_or_none()
            if user is not None:
                session.delete(user)
        session.commit()


def main() -> None:
    suffix = uuid.uuid4().hex[:8]
    tenant_a = f"rls-a-{suffix}"
    tenant_b = f"rls-b-{suffix}"
    email_a = f"rls-a-{suffix}@example.com"
    email_b = f"rls-b-{suffix}@example.com"
    tenant_ids = [tenant_a, tenant_b]
    emails = [email_a, email_b]
    now = datetime.now(timezone.utc)

    # --- 1. Non-owner role + FORCE RLS catalog checks --------------------
    with engine.connect() as connection:
        role = connection.execute(
            text(
                "SELECT rolsuper, rolbypassrls, rolcreatedb, rolcreaterole "
                "FROM pg_roles WHERE rolname = :role"
            ),
            {"role": APP_ROLE},
        ).one_or_none()
        assert role is not None, f"missing DB role {APP_ROLE}"
        assert role.rolsuper is False
        assert role.rolbypassrls is False
        assert role.rolcreatedb is False
        assert role.rolcreaterole is False

        for table in RLS_TABLES:
            row = connection.execute(
                text(
                    "SELECT c.relrowsecurity, c.relforcerowsecurity, "
                    "pg_get_userbyid(c.relowner) AS owner "
                    "FROM pg_class c "
                    "JOIN pg_namespace n ON n.oid = c.relnamespace "
                    "WHERE n.nspname = 'public' AND c.relname = :table"
                ),
                {"table": table},
            ).one_or_none()
            assert row is not None, table
            assert row.relrowsecurity is True, f"RLS not enabled on {table}"
            assert row.relforcerowsecurity is True, f"FORCE RLS missing on {table}"
            assert row.owner != APP_ROLE, f"{table} must not be owned by app role"

        for table in RLS_TABLES:
            policy = connection.execute(
                text(
                    "SELECT qual, with_check FROM pg_policies "
                    "WHERE schemaname = 'public' AND tablename = :table "
                    "AND policyname = 'tenant_isolation'"
                ),
                {"table": table},
            ).one_or_none()
            assert policy is not None, f"missing tenant_isolation policy on {table}"
            assert "app.current_tenant_id" in (policy.qual or "")
            assert "app.current_tenant_id" in (policy.with_check or "")

        can_select = connection.execute(
            text("SELECT has_table_privilege(:role, 'public.incidents', 'SELECT')"),
            {"role": APP_ROLE},
        ).scalar_one()
        can_delete = connection.execute(
            text("SELECT has_table_privilege(:role, 'public.incidents', 'DELETE')"),
            {"role": APP_ROLE},
        ).scalar_one()
        assert can_select is True and can_delete is True
    print(
        f"catalog   -> non-owner role, {len(RLS_TABLES)} FORCE RLS tables, policies verified"
    )

    # --- 2. Seed two isolated tenants ------------------------------------
    mapping_a_id = uuid.uuid4()
    mapping_b_id = uuid.uuid4()
    incident_a_id = uuid.uuid4()
    incident_b_id = uuid.uuid4()
    user_a_id = uuid.uuid4()
    user_b_id = uuid.uuid4()

    with SessionLocal() as session:
        session.add_all(
            [
                Tenant(tenant_id=tenant_a, name=f"RLS A {suffix}", slug=tenant_a),
                Tenant(tenant_id=tenant_b, name=f"RLS B {suffix}", slug=tenant_b),
            ]
        )
        session.flush()
        session.add_all(
            [
                User(
                    user_id=user_a_id,
                    tenant_id=tenant_a,
                    email=email_a,
                    display_name="RLS A",
                    role="owner",
                    is_active=True,
                ),
                User(
                    user_id=user_b_id,
                    tenant_id=tenant_b,
                    email=email_b,
                    display_name="RLS B",
                    role="owner",
                    is_active=True,
                ),
            ]
        )
        session.flush()
        session.add_all(
            [
                Membership(
                    membership_id=uuid.uuid4(),
                    user_id=user_a_id,
                    tenant_id=tenant_a,
                    role="owner",
                    status="active",
                ),
                Membership(
                    membership_id=uuid.uuid4(),
                    user_id=user_b_id,
                    tenant_id=tenant_b,
                    role="owner",
                    status="active",
                ),
            ]
        )
        session.add_all(
            [
                RepositoryMapping(
                    mapping_id=mapping_a_id,
                    tenant_id=tenant_a,
                    service=f"rls-service-a-{suffix}",
                    repo_full_name="example/rls-a",
                ),
                RepositoryMapping(
                    mapping_id=mapping_b_id,
                    tenant_id=tenant_b,
                    service=f"rls-service-b-{suffix}",
                    repo_full_name="example/rls-b",
                ),
            ]
        )
        session.flush()
        session.add_all(
            [
                Incident(
                    incident_id=incident_a_id,
                    thread_id=f"inc-rls-a-{suffix}",
                    source="cloudwatch",
                    service=f"rls-service-a-{suffix}",
                    tenant_id=tenant_a,
                    error_class="RuntimeError",
                    severity="high",
                    status="pending",
                    repository_mapping_id=mapping_a_id,
                ),
                Incident(
                    incident_id=incident_b_id,
                    thread_id=f"inc-rls-b-{suffix}",
                    source="cloudwatch",
                    service=f"rls-service-b-{suffix}",
                    tenant_id=tenant_b,
                    error_class="RuntimeError",
                    severity="high",
                    status="pending",
                    repository_mapping_id=mapping_b_id,
                ),
            ]
        )
        session.flush()
        session.add_all(
            [
                AuditLog(
                    tenant_id=tenant_a,
                    incident_id=incident_a_id,
                    action="rls.seed",
                    actor="test",
                    details={"tenant": "a"},
                ),
                AuditLog(
                    tenant_id=tenant_b,
                    incident_id=incident_b_id,
                    action="rls.seed",
                    actor="test",
                    details={"tenant": "b"},
                ),
            ]
        )
        session.add_all(
            [
                ProcessedAlert(
                    alerts_signature=f"rls-a-{suffix}",
                    source="cloudwatch",
                    service=f"rls-service-a-{suffix}",
                    tenant_id=tenant_a,
                    error_class="RuntimeError",
                    severity="high",
                    first_seen=now,
                    last_seen=now,
                    count=1,
                ),
                ProcessedAlert(
                    alerts_signature=f"rls-b-{suffix}",
                    source="cloudwatch",
                    service=f"rls-service-b-{suffix}",
                    tenant_id=tenant_b,
                    error_class="RuntimeError",
                    severity="high",
                    first_seen=now,
                    last_seen=now,
                    count=1,
                ),
            ]
        )
        session.commit()

    app_engine = _app_engine()
    try:
        # --- 3. No tenant context -> fail closed -------------------------
        with app_engine.connect() as connection:
            with connection.begin():
                for table in (
                    "incidents",
                    "memberships",
                    "repository_mappings",
                    "audit_logs",
                    "processed_alerts",
                    "users",
                    "tenants",
                    "refresh_tokens",
                ):
                    count = connection.execute(
                        text(
                            f"SELECT count(*) FROM {table} "
                            "WHERE tenant_id IN (:a, :b)"
                        ),
                        {"a": tenant_a, "b": tenant_b},
                    ).scalar_one()
                    assert count == 0, f"{table} leaked {count} rows without context"
        print("no context-> all protected tables fail closed (0 rows)")

        # --- 4. Tenant A context cannot read Tenant B --------------------
        with app_engine.connect() as connection:
            with connection.begin():
                connection.execute(
                    text("SELECT set_config('app.current_tenant_id', :tenant, true)"),
                    {"tenant": tenant_a},
                )
                for table in (
                    "incidents",
                    "memberships",
                    "repository_mappings",
                    "audit_logs",
                    "processed_alerts",
                    "users",
                    "tenants",
                ):
                    leaked = connection.execute(
                        text(
                            f"SELECT count(*) FROM {table} WHERE tenant_id = :b"
                        ),
                        {"b": tenant_b},
                    ).scalar_one()
                    assert leaked == 0, f"{table} exposed tenant B explicitly"
                    own = connection.execute(
                        text(
                            f"SELECT count(*) FROM {table} WHERE tenant_id = :a"
                        ),
                        {"a": tenant_a},
                    ).scalar_one()
                    assert own >= 1, f"{table} did not return tenant A's own row"

                # Explicit cross-tenant UPDATE must affect zero rows.
                updated = connection.execute(
                    text(
                        "UPDATE incidents SET status = 'tampered' "
                        "WHERE tenant_id = :b"
                    ),
                    {"b": tenant_b},
                )
                assert updated.rowcount == 0
        print("tenant A  -> explicit tenant B queries/updates blocked by RLS")

        # --- 5. WITH CHECK blocks cross-tenant INSERT --------------------
        insert_blocked = False
        with app_engine.connect() as connection:
            try:
                with connection.begin():
                    connection.execute(
                        text(
                            "SELECT set_config('app.current_tenant_id', :tenant, true)"
                        ),
                        {"tenant": tenant_a},
                    )
                    connection.execute(
                        text(
                            "INSERT INTO tenant_settings (tenant_id, key, value) "
                            "VALUES (:tenant, 'rls.cross_tenant', '{}'::jsonb)"
                        ),
                        {"tenant": tenant_b},
                    )
            except Exception:
                insert_blocked = True
        assert insert_blocked, "cross-tenant INSERT was not blocked by RLS WITH CHECK"
        print("with check-> cross-tenant INSERT rejected by RLS")

        # --- 6. Legacy app.tenant_id setting still supported -------------
        with app_engine.connect() as connection:
            with connection.begin():
                connection.execute(
                    text("SELECT set_config('app.tenant_id', :tenant, true)"),
                    {"tenant": tenant_b},
                )
                rows = connection.execute(
                    text(
                        "SELECT tenant_id FROM incidents WHERE tenant_id IN (:a, :b)"
                    ),
                    {"a": tenant_a, "b": tenant_b},
                ).scalars().all()
                assert rows == [tenant_b], rows
        print("legacy ctx-> app.tenant_id scopes correctly to tenant B")

        # --- 7. FastAPI dependency propagates tenant context -------------
        mini_app = FastAPI()

        @mini_app.get("/ctx")
        def ctx_endpoint(principal: Principal = Depends(get_principal)) -> dict:
            tenant_from_context, _ = get_tenant_context()
            return {
                "principal_tenant": principal.tenant_id,
                "context_tenant": tenant_from_context,
                "role": principal.role,
            }

        token = create_access_token(
            tenant_id=tenant_a,
            subject=email_a,
            role="owner",
            user_id=user_a_id,
            email=email_a,
            display_name="RLS A",
            token_version=0,
        )
        with TestClient(mini_app) as client:
            response = client.get(
                "/ctx", headers={"Authorization": f"Bearer {token}"}
            )
        assert response.status_code == 200, response.text
        assert response.json() == {
            "principal_tenant": tenant_a,
            "context_tenant": tenant_a,
            "role": "owner",
        }, response.json()
        print("fastapi   -> DB-validated principal sets request tenant context")

        print(
            "[ok] RLS enforcement checks passed "
            "(non-owner role, FORCE RLS, fail-closed policies, cross-tenant isolation)"
        )
    finally:
        app_engine.dispose()
        _cleanup(tenant_ids, emails)
        with SessionLocal() as session:
            remaining = session.execute(
                select(Tenant).where(Tenant.tenant_id.in_(tenant_ids))
            ).scalars().all()
            assert remaining == []


if __name__ == "__main__":
    main()
