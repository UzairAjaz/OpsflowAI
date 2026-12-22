from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, select, text
from sqlalchemy.engine import make_url

from api.auth import Principal, get_principal
from api.main import app
from api.security import sign_payload
from app.agents.health.service import create_health_scan, run_health_scan
from app.agents.health.worker import run_scheduled_scans
from app.agents.runtime.contracts import FindingDraft
from app.agents.runtime.kill_switch import health_platform_kill_switch_active, health_status
from app.agents.runtime.locks import claim_scan, release_scan
from app.config import settings
from db.models import (
    AuditLog,
    HealthFinding,
    HealthLLMCache,
    HealthScan,
    RepositoryMapping,
    Tenant,
)
from db.session import SessionLocal
from db.tenant_context import set_tenant_context


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def _init_repo(root: Path) -> str:
    _git(root, "init", "-q")
    _git(root, "config", "user.email", "qa@example.com")
    _git(root, "config", "user.name", "QA")
    (root / "app").mkdir(parents=True, exist_ok=True)
    (root / "app" / "sample.py").write_text(
        "def divide(x):\n    return 1 / x\n",
        encoding="utf-8",
    )
    _git(root, "add", ".")
    _git(root, "commit", "-q", "-m", "init")
    return _git(root, "rev-parse", "HEAD")


def _cleanup_tenant(tenant_id: str) -> None:
    with SessionLocal() as session:
        session.execute(delete(HealthFinding).where(HealthFinding.tenant_id == tenant_id))
        session.execute(delete(HealthLLMCache).where(HealthLLMCache.tenant_id == tenant_id))
        session.execute(delete(HealthScan).where(HealthScan.tenant_id == tenant_id))
        session.execute(delete(AuditLog).where(AuditLog.tenant_id == tenant_id))
        session.execute(
            delete(RepositoryMapping).where(RepositoryMapping.tenant_id == tenant_id)
        )
        session.execute(delete(Tenant).where(Tenant.tenant_id == tenant_id))
        session.commit()


def _cleanup_mapping(mapping_id: uuid.UUID, *, tenant_id: str = "retriva") -> None:
    with SessionLocal() as session:
        session.execute(delete(HealthFinding).where(HealthFinding.mapping_id == mapping_id))
        session.execute(delete(HealthLLMCache).where(HealthLLMCache.mapping_id == mapping_id))
        session.execute(delete(HealthScan).where(HealthScan.mapping_id == mapping_id))
        session.execute(
            delete(AuditLog).where(
                AuditLog.tenant_id == tenant_id,
                AuditLog.details["mapping_id"].astext == str(mapping_id),
            )
        )
        session.execute(
            delete(RepositoryMapping).where(RepositoryMapping.mapping_id == mapping_id)
        )
        session.commit()


def _app_role_engine():
    url = make_url(settings.database_url).set(
        username="opsflow_app_user",
        password="opsflow_app_user",
    )
    return create_engine(url, future=True)


def check_rls_health_tables() -> None:
    suffix = uuid.uuid4().hex[:8]
    tenant_a = f"health-rls-a-{suffix}"
    tenant_b = f"health-rls-b-{suffix}"
    mapping_a = uuid.uuid4()
    mapping_b = uuid.uuid4()
    scan_a = uuid.uuid4()
    scan_b = uuid.uuid4()
    finding_a = uuid.uuid4()
    finding_b = uuid.uuid4()
    with SessionLocal() as session:
        session.add_all(
            [
                Tenant(tenant_id=tenant_a, name=f"Health RLS A {suffix}", slug=tenant_a),
                Tenant(tenant_id=tenant_b, name=f"Health RLS B {suffix}", slug=tenant_b),
            ]
        )
        session.flush()
        session.add_all(
            [
                RepositoryMapping(
                    mapping_id=mapping_a,
                    tenant_id=tenant_a,
                    service=f"health-rls-a-{suffix}",
                    repo_full_name=f"example/health-rls-a-{suffix}",
                ),
                RepositoryMapping(
                    mapping_id=mapping_b,
                    tenant_id=tenant_b,
                    service=f"health-rls-b-{suffix}",
                    repo_full_name=f"example/health-rls-b-{suffix}",
                ),
            ]
        )
        session.flush()
        for scan_id, finding_id, tenant_id, mapping_id, key in (
            (scan_a, finding_a, tenant_a, mapping_a, f"rls-a-{suffix}"),
            (scan_b, finding_b, tenant_b, mapping_b, f"rls-b-{suffix}"),
        ):
            session.add(
                HealthScan(
                    scan_id=scan_id,
                    tenant_id=tenant_id,
                    mapping_id=mapping_id,
                    trigger="manual",
                    status="completed",
                    base_branch="main",
                    stats={},
                )
            )
            session.flush()
            session.add(
                HealthFinding(
                    finding_id=finding_id,
                    tenant_id=tenant_id,
                    mapping_id=mapping_id,
                    last_scan_id=scan_id,
                    fingerprint=(key + "0" * 64)[:64],
                    agent="repository_health",
                    rule_id="unused_import",
                    category="unused_code",
                    severity="low",
                    confidence=0.9,
                    status="open",
                    source="deterministic",
                    auto_fixable=True,
                    file_path="app/sample.py",
                    line_start=1,
                    line_end=1,
                    title="QA RLS finding",
                    explanation="QA RLS verification row",
                    evidence={"excerpt": "import os"},
                )
            )
            session.add(
                HealthLLMCache(
                    cache_key=key,
                    tenant_id=tenant_id,
                    mapping_id=mapping_id,
                    model="qa-model",
                    prompt_version="qa-v1",
                    file_blob_sha="sha",
                    findings=[],
                )
            )
        session.commit()

    app_engine = _app_role_engine()
    try:
        with app_engine.connect() as connection:
            with connection.begin():
                for table in ("health_scans", "health_findings", "health_llm_cache"):
                    count = connection.execute(
                        text(
                            f"SELECT count(*) FROM {table} WHERE tenant_id IN (:a, :b)"
                        ),
                        {"a": tenant_a, "b": tenant_b},
                    ).scalar_one()
                    assert count == 0, f"{table} leaked without tenant context"

            with connection.begin():
                connection.execute(
                    text("SELECT set_config('app.current_tenant_id', :tenant, true)"),
                    {"tenant": tenant_a},
                )
                for table in ("health_scans", "health_findings", "health_llm_cache"):
                    leaked = connection.execute(
                        text(
                            f"SELECT count(*) FROM {table} WHERE tenant_id = :b"
                        ),
                        {"b": tenant_b},
                    ).scalar_one()
                    assert leaked == 0, f"{table} exposed tenant B to tenant A"
                    own = connection.execute(
                        text(
                            f"SELECT count(*) FROM {table} WHERE tenant_id = :a"
                        ),
                        {"a": tenant_a},
                    ).scalar_one()
                    assert own >= 1, f"{table} hid tenant A's own row"
                updated = connection.execute(
                    text(
                        "UPDATE health_findings SET status = 'tampered' "
                        "WHERE finding_id = :finding_id"
                    ),
                    {"finding_id": finding_b},
                )
                assert updated.rowcount == 0, "cross-tenant health update was allowed"
    finally:
        app_engine.dispose()
        _cleanup_tenant(tenant_a)
        _cleanup_tenant(tenant_b)
    print("rls       -> health tables fail closed and isolate tenants under app role")


def check_rbac_and_cross_tenant() -> None:
    other_tenant = f"health-qa-other-{uuid.uuid4().hex[:8]}"
    mapping_id = uuid.uuid4()
    other_mapping_id = uuid.uuid4()
    scan_id = uuid.uuid4()
    other_scan_id = uuid.uuid4()
    finding_id = uuid.uuid4()
    other_finding_id = uuid.uuid4()
    service_name = f"health-qa-{uuid.uuid4().hex[:8]}"

    with SessionLocal() as session:
        if session.get(Tenant, "retriva") is None:
            session.add(Tenant(tenant_id="retriva", name="Retriva AI", slug="retriva"))
            session.flush()
        session.add(Tenant(tenant_id=other_tenant, name=f"Other {other_tenant}", slug=other_tenant))
        session.flush()
        session.add_all(
            [
                RepositoryMapping(
                    mapping_id=mapping_id,
                    tenant_id="retriva",
                    service=service_name,
                    repo_full_name=f"example/{service_name}",
                    target_branch="main",
                    enabled=True,
                    health_scan_enabled=True,
                ),
                RepositoryMapping(
                    mapping_id=other_mapping_id,
                    tenant_id=other_tenant,
                    service=f"{service_name}-other",
                    repo_full_name=f"example/{other_tenant}",
                    target_branch="main",
                    enabled=True,
                ),
            ]
        )
        session.flush()
        for current_scan, current_finding, tenant_id, current_mapping, suffix in (
            (scan_id, finding_id, "retriva", mapping_id, "qa"),
            (other_scan_id, other_finding_id, other_tenant, other_mapping_id, "other"),
        ):
            session.add(
                HealthScan(
                    scan_id=current_scan,
                    tenant_id=tenant_id,
                    mapping_id=current_mapping,
                    trigger="manual",
                    status="completed",
                    requested_by="qa",
                    requested_agents=["repository_health"],
                    base_branch="main",
                    stats={"findings_total": 1},
                )
            )
            session.flush()
            session.add(
                HealthFinding(
                    finding_id=current_finding,
                    tenant_id=tenant_id,
                    mapping_id=current_mapping,
                    last_scan_id=current_scan,
                    fingerprint=(suffix + "0" * 64)[:64],
                    agent="repository_health",
                    rule_id="unused_import",
                    category="unused_code",
                    severity="low",
                    confidence=0.9,
                    status="open",
                    source="deterministic",
                    auto_fixable=True,
                    file_path="app/demo.py",
                    line_start=1,
                    line_end=1,
                    title="QA finding",
                    explanation="QA RBAC finding",
                    evidence={"excerpt": "import os"},
                )
            )
        session.commit()

    originals = (
        settings.health_agent_enabled,
        settings.health_webhook_secret,
        settings.health_llm_enabled,
        settings.code_fix_enabled,
        settings.code_fix_analysis_only,
    )
    settings.health_agent_enabled = True
    settings.health_llm_enabled = False
    settings.code_fix_enabled = True
    settings.code_fix_analysis_only = False

    def _override_as(role: str):
        def _dependency():
            set_tenant_context("retriva")
            return Principal(
                user_id=None,
                tenant_id="retriva",
                subject=f"qa-{role}",
                role=role,
            )

        return _dependency

    client = TestClient(app, raise_server_exceptions=False)
    try:
        for role in ("viewer", "approver"):
            app.dependency_overrides[get_principal] = _override_as(role)
            findings = client.get(f"/api/v1/repository-health/findings?mapping_id={mapping_id}")
            assert findings.status_code == 200, findings.text
            assert client.post(
                "/api/v1/repository-health/scans",
                json={"mapping_id": str(mapping_id)},
            ).status_code == 403
            assert client.post(
                f"/api/v1/repository-health/findings/{finding_id}/ignore", json={}
            ).status_code == 403
            assert client.post(
                f"/api/v1/repository-health/findings/{finding_id}/reopen", json={}
            ).status_code == 403
            assert client.post(
                f"/api/v1/repository-health/findings/{finding_id}/feedback",
                json={"decision": "accepted"},
            ).status_code == 403
            assert client.post(
                f"/api/v1/repository-health/findings/{finding_id}/draft-pr", json={}
            ).status_code == 403
            assert client.put(
                "/api/v1/repository-health/settings",
                json={"enabled": True},
            ).status_code == 403
        print("rbac      -> viewer/approver read-only; mutations denied")

        app.dependency_overrides[get_principal] = _override_as("responder")
        with patch("api.services.repository_health.enqueue_health_scan") as fake_enqueue:
            queued = client.post(
                "/api/v1/repository-health/scans",
                json={"mapping_id": str(mapping_id)},
            )
            assert queued.status_code == 202, queued.text
            assert fake_enqueue.called
        assert client.post(
            f"/api/v1/repository-health/findings/{finding_id}/ignore",
            json={"reason": "qa"},
        ).status_code == 200
        assert client.post(
            f"/api/v1/repository-health/findings/{finding_id}/reopen", json={}
        ).status_code == 200
        assert client.post(
            f"/api/v1/repository-health/findings/{finding_id}/feedback",
            json={"decision": "accepted", "note": "qa"},
        ).status_code == 200
        assert client.post(
            f"/api/v1/repository-health/findings/{finding_id}/draft-pr", json={}
        ).status_code == 403
        assert client.put(
            "/api/v1/repository-health/settings",
            json={"enabled": True},
        ).status_code == 403
        print("rbac      -> responder can scan/ignore/reopen/feedback; cannot open PR/change switch")

        app.dependency_overrides[get_principal] = _override_as("admin")
        with patch(
            "api.services.repository_health.open_fix_pr",
            return_value={
                "status": "pr_opened",
                "finding_id": str(finding_id),
                "pr_number": 88,
                "pr_url": "https://github.com/example/repo/pull/88",
            },
        ) as fake_fix:
            draft = client.post(
                f"/api/v1/repository-health/findings/{finding_id}/draft-pr", json={}
            )
            assert draft.status_code == 200, draft.text
            assert draft.json()["pr_number"] == 88
            assert fake_fix.called
        with patch("api.services.repository_health.set_bool") as fake_set_bool, patch(
            "api.services.repository_health.add_audit"
        ) as fake_audit:
            switch = client.put(
                "/api/v1/repository-health/settings",
                json={"enabled": True, "reason": "qa"},
            )
            assert switch.status_code == 200, switch.text
            assert fake_set_bool.called
            assert fake_audit.called
        print("rbac      -> admin can open Draft PR and change health switch")

        for path, method in (
            (f"/api/v1/repository-health/scans/{other_scan_id}", "get"),
            (f"/api/v1/repository-health/scans/{other_scan_id}/sarif", "get"),
        ):
            response = getattr(client, method)(path)
            assert response.status_code == 404, (path, response.text)
        for action in ("ignore", "reopen", "feedback", "draft-pr"):
            body = {"decision": "accepted"} if action == "feedback" else {}
            response = client.post(
                f"/api/v1/repository-health/findings/{other_finding_id}/{action}",
                json=body,
            )
            assert response.status_code == 404, (action, response.text)
        assert client.get(
            f"/api/v1/repository-health/summary?mapping_id={other_mapping_id}"
        ).status_code == 404
        cross_findings = client.get(
            f"/api/v1/repository-health/findings?mapping_id={other_mapping_id}"
        )
        assert cross_findings.status_code == 200
        assert cross_findings.json()["total"] == 0
        print("tenant    -> cross-tenant health reads/mutations rejected or empty")

        # Kill switches + webhook edge cases.
        app.dependency_overrides.pop(get_principal, None)
        settings.health_agent_enabled = False
        assert health_platform_kill_switch_active() is True
        disabled = client.post(
            "/api/v1/repository-health/scans",
            json={"mapping_id": str(mapping_id)},
        )
        assert disabled.status_code == 409, disabled.text
        settings.health_agent_enabled = True
        with patch(
            "app.agents.runtime.kill_switch.platform_kill_switch_active",
            return_value=True,
        ):
            assert health_platform_kill_switch_active() is True
            status_payload = health_status()
            assert status_payload["platform_kill_switch_active"] is True
            assert status_payload["enabled"] is False
            assert run_scheduled_scans() == []

        settings.health_webhook_secret = ""
        no_secret = client.post(
            "/api/v1/webhooks/github",
            content=b"{}",
            headers={"X-GitHub-Event": "push"},
        )
        assert no_secret.status_code == 503, no_secret.text
        settings.health_webhook_secret = "qa-webhook-secret"
        body = json.dumps({"zen": "hi"}).encode("utf-8")
        ignored = client.post(
            "/api/v1/webhooks/github",
            content=body,
            headers={
                "X-GitHub-Event": "issues",
                "X-Hub-Signature-256": sign_payload(
                    settings.health_webhook_secret, body
                ),
            },
        )
        assert ignored.status_code == 202, ignored.text
        assert ignored.json()["status"] == "ignored"
        bad_json = b"not json"
        invalid = client.post(
            "/api/v1/webhooks/github",
            content=bad_json,
            headers={
                "X-GitHub-Event": "push",
                "X-Hub-Signature-256": sign_payload(
                    settings.health_webhook_secret, bad_json
                ),
            },
        )
        assert invalid.status_code == 400, invalid.text
        print("gates     -> health/platform kill switches + webhook edge cases OK")
    finally:
        app.dependency_overrides.pop(get_principal, None)
        settings.health_agent_enabled = originals[0]
        settings.health_webhook_secret = originals[1]
        settings.health_llm_enabled = originals[2]
        settings.code_fix_enabled = originals[3]
        settings.code_fix_analysis_only = originals[4]
        _cleanup_mapping(mapping_id)
        _cleanup_tenant(other_tenant)


def check_scan_locks() -> None:
    tenant_id = f"health-lock-{uuid.uuid4().hex[:8]}"
    mapping_id = uuid.uuid4()
    with SessionLocal() as session:
        session.add(Tenant(tenant_id=tenant_id, name="Health Lock", slug=tenant_id))
        session.flush()
        session.add(
            RepositoryMapping(
                mapping_id=mapping_id,
                tenant_id=tenant_id,
                service=f"health-lock-{tenant_id}",
                repo_full_name=f"example/{tenant_id}",
                target_branch="main",
                enabled=True,
            )
        )
        session.commit()
    try:
        with SessionLocal() as session:
            mapping = session.get(RepositoryMapping, mapping_id)
            scan = create_health_scan(
                session,
                mapping,
                trigger="manual",
                requested_by="qa",
                requested_agents=["repository_health"],
            )
            scan_id = scan.scan_id
        assert claim_scan(scan_id) is True
        assert claim_scan(scan_id) is False
        with SessionLocal() as session:
            row = session.get(HealthScan, scan_id)
            assert row.status == "running"
            assert row.processing_lock is True
            assert row.processing_lock_at is not None
        release_scan(scan_id)
        with SessionLocal() as session:
            row = session.get(HealthScan, scan_id)
            assert row.processing_lock is False
            assert row.processing_lock_at is None
        assert claim_scan(scan_id) is True
        stale_time = datetime.now(timezone.utc) - timedelta(hours=2)
        with SessionLocal() as session:
            row = session.get(HealthScan, scan_id)
            row.processing_lock_at = stale_time
            row.status = "running"
            session.commit()
        assert claim_scan(scan_id, now=datetime.now(timezone.utc)) is True
        release_scan(scan_id)
        print("locks     -> atomic claim, release, stale recovery OK")
    finally:
        _cleanup_tenant(tenant_id)


def check_llm_cache() -> None:
    tenant_id = f"health-llm-{uuid.uuid4().hex[:8]}"
    mapping_id = uuid.uuid4()
    originals = (
        settings.health_agent_enabled,
        settings.health_llm_enabled,
        settings.code_fix_enabled,
        settings.code_fix_analysis_only,
        settings.health_llm_max_files,
        settings.health_llm_max_seconds,
    )
    settings.health_agent_enabled = True
    settings.health_llm_enabled = True
    settings.code_fix_enabled = True
    settings.code_fix_analysis_only = False
    settings.health_llm_max_files = 5
    settings.health_llm_max_seconds = 60

    with tempfile.TemporaryDirectory(prefix="opsflow-health-llm-qa-") as tmp:
        root = Path(tmp)
        sha = _init_repo(root)
        with SessionLocal() as session:
            session.add(Tenant(tenant_id=tenant_id, name="Health LLM", slug=tenant_id))
            session.flush()
            session.add(
                RepositoryMapping(
                    mapping_id=mapping_id,
                    tenant_id=tenant_id,
                    service=f"health-llm-{tenant_id}",
                    repo_full_name=f"example/{tenant_id}",
                    target_branch="main",
                    local_repo_root=str(root),
                    enabled=True,
                )
            )
            session.commit()

        class LocalClient:
            def get_branch_sha(self, branch: str) -> str:
                return sha

        call_count = {"n": 0}

        def fake_review(source, *, hints=None, invoke=None):
            call_count["n"] += 1
            return [
                FindingDraft(
                    rule_id="llm_division_review",
                    category="bug_risk",
                    severity="medium",
                    title="Division by zero risk",
                    explanation="x may be zero.",
                    file_path=source.path,
                    line_start=2,
                    line_end=2,
                    evidence="return 1 / x",
                    evidence_data={
                        "excerpt": "return 1 / x",
                        "discriminator": "division",
                    },
                    suggested_fix="Validate x.",
                    confidence=0.8,
                    source="llm",
                    agent="repository_health",
                )
            ]

        try:
            with patch(
                "app.agents.health.llm.review_file_with_llm",
                side_effect=fake_review,
            ):
                with SessionLocal() as session:
                    mapping = session.get(RepositoryMapping, mapping_id)
                    scan1 = create_health_scan(
                        session,
                        mapping,
                        trigger="manual",
                        requested_by="qa",
                        requested_agents=["repository_health"],
                        use_llm=True,
                    )
                    scan1_id = scan1.scan_id
                result1 = run_health_scan(
                    scan1_id,
                    tenant_id=tenant_id,
                    client_factory=lambda _mapping: LocalClient(),
                )
                assert result1["status"] == "completed", result1
                assert call_count["n"] == 1
                assert result1["stats"]["llm"]["llm_files_reviewed"] == 1
                assert result1["stats"]["llm"]["llm_cache_hits"] == 0
                with SessionLocal() as session:
                    cache_rows = (
                        session.execute(
                            select(HealthLLMCache).where(
                                HealthLLMCache.mapping_id == mapping_id
                            )
                        )
                        .scalars()
                        .all()
                    )
                    assert len(cache_rows) == 1
                    llm_findings = (
                        session.execute(
                            select(HealthFinding).where(
                                HealthFinding.mapping_id == mapping_id,
                                HealthFinding.source == "llm",
                            )
                        )
                        .scalars()
                        .all()
                    )
                    assert len(llm_findings) == 1

                with SessionLocal() as session:
                    mapping = session.get(RepositoryMapping, mapping_id)
                    scan2 = create_health_scan(
                        session,
                        mapping,
                        trigger="manual",
                        requested_by="qa",
                        requested_agents=["repository_health"],
                        use_llm=True,
                    )
                    scan2_id = scan2.scan_id
                result2 = run_health_scan(
                    scan2_id,
                    tenant_id=tenant_id,
                    client_factory=lambda _mapping: LocalClient(),
                )
                assert result2["status"] == "completed", result2
                assert call_count["n"] == 1, "LLM cache was not reused"
                assert result2["stats"]["llm"]["llm_cache_hits"] == 1
                assert result2["stats"]["llm"]["llm_files_reviewed"] == 0
        finally:
            _cleanup_tenant(tenant_id)
            settings.health_agent_enabled = originals[0]
            settings.health_llm_enabled = originals[1]
            settings.code_fix_enabled = originals[2]
            settings.code_fix_analysis_only = originals[3]
            settings.health_llm_max_files = originals[4]
            settings.health_llm_max_seconds = originals[5]
    print("llm-cache -> second scan reuses persisted per-tenant LLM cache")


def check_fixer_prerequisites() -> None:
    tenant_id = f"health-prereq-{uuid.uuid4().hex[:8]}"
    mapping_id = uuid.uuid4()
    scan_id = uuid.uuid4()
    finding_id = uuid.uuid4()
    originals = (
        settings.health_agent_enabled,
        settings.code_fix_enabled,
        settings.code_fix_analysis_only,
    )
    settings.health_agent_enabled = True
    settings.code_fix_enabled = True
    settings.code_fix_analysis_only = False
    with SessionLocal() as session:
        session.add(Tenant(tenant_id=tenant_id, name="Health Prereq", slug=tenant_id))
        session.flush()
        session.add(
            RepositoryMapping(
                mapping_id=mapping_id,
                tenant_id=tenant_id,
                service=f"health-prereq-{tenant_id}",
                repo_full_name=f"example/{tenant_id}",
                target_branch="main",
                local_repo_root=None,
                test_command=None,
                enabled=True,
            )
        )
        session.flush()
        session.add(
            HealthScan(
                scan_id=scan_id,
                tenant_id=tenant_id,
                mapping_id=mapping_id,
                trigger="manual",
                status="completed",
                base_branch="main",
                stats={},
            )
        )
        session.flush()
        session.add(
            HealthFinding(
                finding_id=finding_id,
                tenant_id=tenant_id,
                mapping_id=mapping_id,
                last_scan_id=scan_id,
                fingerprint="9" * 64,
                agent="repository_health",
                rule_id="unused_import",
                category="unused_code",
                severity="low",
                confidence=0.9,
                status="open",
                source="deterministic",
                auto_fixable=True,
                file_path="app/demo.py",
                line_start=1,
                line_end=1,
                title="Unused import",
                explanation="Unused import.",
                evidence={"excerpt": "import os", "lineno": 1, "alias_name": "os", "asname": None, "import_kind": "import"},
            )
        )
        session.commit()

    def _forbidden_client(_mapping):
        raise AssertionError("GitHub client must not be created when prerequisites fail")

    from app.agents.health.fixer import open_fix_pr

    try:
        no_root = open_fix_pr(
            finding_id,
            tenant_id,
            actor="qa",
            manual=True,
            client_factory=_forbidden_client,
        )
        assert no_root["status"] == "prerequisites_missing", no_root
        assert no_root["reason"] == "repo_root_missing", no_root
        with tempfile.TemporaryDirectory(prefix="opsflow-health-prereq-") as tmp:
            with SessionLocal() as session:
                mapping = session.get(RepositoryMapping, mapping_id)
                mapping.local_repo_root = tmp
                session.commit()
            no_tests = open_fix_pr(
                finding_id,
                tenant_id,
                actor="qa",
                manual=True,
                client_factory=_forbidden_client,
            )
            assert no_tests["status"] == "prerequisites_missing", no_tests
            assert no_tests["reason"] == "test_command_missing", no_tests
        with SessionLocal() as session:
            row = session.get(HealthFinding, finding_id)
            assert row.fix_status == "test_command_missing"
            assert row.pr_number is None
        print("prereq    -> missing local repo/tests fail closed before GitHub calls")
    finally:
        _cleanup_tenant(tenant_id)
        settings.health_agent_enabled = originals[0]
        settings.code_fix_enabled = originals[1]
        settings.code_fix_analysis_only = originals[2]


def main() -> None:
    check_rls_health_tables()
    check_rbac_and_cross_tenant()
    check_scan_locks()
    check_llm_cache()
    check_fixer_prerequisites()
    print("repository health QA checks passed")


if __name__ == "__main__":
    main()
