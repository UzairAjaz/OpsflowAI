from __future__ import annotations

import uuid

from fastapi.testclient import TestClient

from api.main import app
from db.models import RepositoryMapping, Tenant
from db.session import SessionLocal

SERVICE = f"ui-test-{uuid.uuid4().hex[:8]}"


def main() -> None:
    client = TestClient(app, raise_server_exceptions=False)
    with SessionLocal() as session:
        tenant_existed = session.get(Tenant, "retriva") is not None

    mapping_id: str | None = None
    try:
        me = client.get("/api/v1/auth/me")
        assert me.status_code == 200, me.text
        assert me.json()["tenant_id"] == "retriva"
        print("auth      ->", me.json())

        incidents = client.get("/api/v1/incidents")
        assert incidents.status_code == 200, incidents.text
        payload = incidents.json()
        assert "items" in payload and "total" in payload
        for item in payload["items"]:
            assert item["occurrences"] >= 1
            assert item["stage"]
        print("incidents ->", payload["total"])

        if payload["items"]:
            thread_id = payload["items"][0]["thread_id"]
            detail = client.get(f"/api/v1/incidents/{thread_id}")
            assert detail.status_code == 200, detail.text
            body = detail.json()
            assert "timeline" in body
            assert "project" in body
            print("detail    ->", body["thread_id"], body["stage"])

        bad_cursor = client.get("/api/v1/incidents?cursor=bad")
        assert bad_cursor.status_code == 400
        cross_tenant = client.get("/api/v1/incidents?tenant_id=acme")
        assert cross_tenant.status_code == 403
        print("filters   -> cursor/tenant guards ok")

        summary = client.get("/api/v1/dashboard/summary")
        assert summary.status_code == 200, summary.text
        assert "open" in summary.json()
        trend = client.get("/api/v1/dashboard/trend?days=7")
        assert trend.status_code == 200, trend.text
        assert len(trend.json()) == 7
        print("dashboard ->", summary.json())

        health = client.get("/api/v1/health/integrations")
        assert health.status_code == 200, health.text
        names = {item["name"] for item in health.json()["integrations"]}
        assert {"Postgres", "Redis", "SQS", "Ollama"} <= names
        print("health    ->", sorted(names))

        pending = client.get("/api/v1/approvals/pending")
        assert pending.status_code == 200, pending.text
        assert "items" in pending.json()
        print("approvals ->", pending.json()["total"])

        kill = client.get("/api/v1/settings/kill-switch")
        assert kill.status_code == 200, kill.text
        assert "global_effective" in kill.json()
        print("killswitch->", kill.json()["global_effective"])

        create = client.post(
            "/api/v1/projects",
            json={
                "tenant_id": "retriva",
                "service": SERVICE,
                "repo_url": "https://github.com/UzairAjaz/Retriva-AI",
                "base_branch": "main",
                "test_command": "python -m pytest tests/test_usage.py",
                "log_group": "/opsflow/retriva-api",
                "enabled": True,
                "code_fix_enabled": True,
            },
        )
        assert create.status_code == 201, create.text
        mapping_id = create.json()["mapping_id"]
        print("project   ->", create.json()["service"])

        duplicate = client.post(
            "/api/v1/projects",
            json={
                "tenant_id": "retriva",
                "service": SERVICE,
                "repo_url": "https://github.com/UzairAjaz/Retriva-AI",
            },
        )
        assert duplicate.status_code == 409

        updated = client.put(
            f"/api/v1/projects/{mapping_id}",
            json={"test_command": "python -m pytest"},
        )
        assert updated.status_code == 200, updated.text
        assert updated.json()["test_command"] == "python -m pytest"

        toggled = client.put(
            f"/api/v1/projects/{mapping_id}/kill-switch",
            json={"enabled": False, "reason": "api check"},
        )
        assert toggled.status_code == 200, toggled.text
        assert toggled.json()["effective_code_fix_enabled"] is False

        deleted = client.delete(f"/api/v1/projects/{mapping_id}")
        assert deleted.status_code == 200, deleted.text
        mapping_id = None
        print("[ok] Step 1 UI API endpoints working.")
    finally:
        if mapping_id:
            client.delete(f"/api/v1/projects/{mapping_id}")
            with SessionLocal() as session:
                row = session.get(RepositoryMapping, uuid.UUID(mapping_id))
                if row is not None:
                    session.delete(row)
                    session.commit()
        if not tenant_existed:
            with SessionLocal() as session:
                tenant = session.get(Tenant, "retriva")
                if tenant is not None:
                    session.delete(tenant)
                    session.commit()


if __name__ == "__main__":
    main()
