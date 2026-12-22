from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from api.main import app
from api.security import sign_payload
from app.agents.health.fixer import open_fix_pr
from app.agents.health.service import create_health_scan, run_health_scan
from app.agents.health.worker import run_scheduled_scans
from app.config import settings
from db.models import (
    AuditLog,
    HealthFinding,
    HealthLLMCache,
    HealthScan,
    RepositoryMapping,
    Tenant,
    TenantSetting,
)
from db.session import SessionLocal
from integrations.github_app import PullRequestInfo


def _git(cwd: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip()


def _init_repo(root: Path) -> str:
    _git(root, "init", "-q")
    _git(root, "config", "user.email", "health-test@example.com")
    _git(root, "config", "user.name", "Health Test")
    (root / "app").mkdir(parents=True, exist_ok=True)
    return _commit(
        root,
        {
            "check_test.py": "print('tests ok')\n",
            "app/sample.py": (
                "import os\n"
                "import sys\n"
                "from typing import Optional\n"
                "\n"
                "def risky(items=[]):\n"
                "    try:\n"
                "        return sys.version, Optional[int], items\n"
                "    except:\n"
                "        pass\n"
                "\n"
                "def leaked():\n"
                '    aws_key = "AKIAIOSFODNN7EXAMPLE"\n'
                "    return aws_key\n"
            )
        },
        "initial commit",
    )


def _commit(root: Path, files: dict[str, str], message: str) -> str:
    for relative, content in files.items():
        target = root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        _git(root, "add", relative)
    _git(root, "commit", "-q", "-m", message)
    return _git(root, "rev-parse", "HEAD")


class FakeGitHubClient:
    def __init__(self, root: Path, branch_sha: str) -> None:
        self.root = root
        self.branch_sha = branch_sha
        self.created_branches: dict[str, str] = {}
        self.created_prs: dict[int, dict] = {}
        self.updated_bodies: dict[int, str] = {}
        self.closed_prs: set[int] = set()
        self.checks_status = "passed"
        self.last_patched_content = ""

    def get_branch_sha(self, branch: str) -> str:
        return self.branch_sha

    def get_commit(self, sha: str) -> dict:
        return {"sha": sha, "commit": {"tree": {"sha": "tree-base"}}}

    def get_file_at_sha(self, path: str, sha: str) -> tuple[str, str]:
        shown = subprocess.run(
            ["git", "show", f"{sha}:{path}"],
            cwd=self.root,
            check=True,
            capture_output=True,
            text=True,
        )
        return shown.stdout, "blob-sha"

    def create_blob(self, content: str) -> str:
        self.last_patched_content = content
        return "blob-fix"

    def create_tree(self, base_tree_sha: str, path: str, blob_sha: str) -> str:
        return "tree-fix"

    def create_commit(self, *, message: str, tree_sha: str, parent_sha: str) -> str:
        return "fix-commit-sha"

    def create_branch(self, *, branch: str, sha: str) -> None:
        self.created_branches[branch] = sha

    def open_draft_pr(self, *, title: str, body: str, head: str, base: str) -> PullRequestInfo:
        number = 100 + len(self.created_prs)
        url = f"https://github.com/example/repo/pull/{number}"
        info = PullRequestInfo(
            number=number,
            url=url,
            state="open",
            draft=True,
            head_sha="fix-commit-sha",
            base_branch=base,
        )
        self.created_prs[number] = {
            "number": number,
            "url": url,
            "head": head,
            "base": base,
            "state": "open",
            "title": title,
            "body": body,
        }
        return info

    def find_open_pull_request(self, *, head_branch: str, base_branch: str):
        for item in self.created_prs.values():
            if (
                item["head"] == head_branch
                and item["base"] == base_branch
                and item["state"] == "open"
            ):
                return PullRequestInfo(
                    number=item["number"],
                    url=item["url"],
                    state="open",
                    draft=True,
                    head_sha="fix-commit-sha",
                    base_branch=base_branch,
                )
        return None

    def wait_for_required_checks(
        self,
        *,
        ref: str,
        required: tuple[str, ...] = ("test", "lint"),
        timeout_seconds: int = 300,
        interval_seconds: int = 10,
    ) -> dict:
        passed = self.checks_status == "passed"
        return {
            "status": self.checks_status,
            "required": list(required),
            "checks": {"test": {"status": "completed", "conclusion": "success" if passed else "failure"}},
            "failed": [] if passed else ["test"],
        }

    def get_pr(self, number: int) -> dict:
        return {"state": self.created_prs[number]["state"], "merged": False}

    def update_pr_body(self, number: int, body: str) -> dict:
        self.updated_bodies[number] = body
        self.created_prs[number]["body"] = body
        return self.created_prs[number]

    def update_pr_state(self, number: int, *, state: str) -> dict:
        self.created_prs[number]["state"] = state
        self.closed_prs.add(number)
        return {"state": state}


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


def _cleanup_retriva_mapping(mapping_id: uuid.UUID) -> None:
    with SessionLocal() as session:
        session.execute(
            delete(HealthFinding).where(HealthFinding.mapping_id == mapping_id)
        )
        session.execute(delete(HealthScan).where(HealthScan.mapping_id == mapping_id))
        session.execute(
            delete(AuditLog).where(
                AuditLog.tenant_id == "retriva",
                AuditLog.details["mapping_id"].astext == str(mapping_id),
            )
        )
        session.execute(
            delete(RepositoryMapping).where(
                RepositoryMapping.mapping_id == mapping_id
            )
        )
        session.commit()


def check_service_scan_and_fixer() -> None:
    tenant_id = f"health-test-{uuid.uuid4().hex[:8]}"
    service_name = f"health-service-{uuid.uuid4().hex[:8]}"
    originals = (
        settings.health_agent_enabled,
        settings.health_llm_enabled,
        settings.code_fix_enabled,
        settings.code_fix_analysis_only,
    )
    settings.health_agent_enabled = True
    settings.health_llm_enabled = False
    settings.code_fix_enabled = True
    settings.code_fix_analysis_only = False

    with tempfile.TemporaryDirectory(prefix="opsflow-health-it-") as tmp:
        root = Path(tmp)
        initial_sha = _init_repo(root)
        fake = FakeGitHubClient(root, initial_sha)
        mapping_id = uuid.uuid4()
        test_command = f"{Path(sys.executable).as_posix()} check_test.py"
        with SessionLocal() as session:
            tenant = Tenant(
                tenant_id=tenant_id,
                name=f"Health Test {tenant_id}",
                slug=tenant_id,
            )
            session.add(tenant)
            session.flush()
            mapping = RepositoryMapping(
                mapping_id=mapping_id,
                tenant_id=tenant_id,
                service=service_name,
                repo_full_name=f"example/health-{tenant_id}",
                target_branch="main",
                local_repo_root=str(root),
                test_command=test_command,
                enabled=True,
                code_fix_enabled=True,
                health_scan_enabled=True,
                health_auto_fix_enabled=False,
                health_severity_threshold="low",
                health_scan_interval_minutes=60,
            )
            session.add(mapping)
            session.commit()

        try:
            with SessionLocal() as session:
                mapping = session.get(RepositoryMapping, mapping_id)
                scan1 = create_health_scan(
                    session,
                    mapping,
                    trigger="manual",
                    requested_by="test-admin",
                    requested_agents=None,
                    use_llm=False,
                )
                scan1_id = scan1.scan_id

            result1 = run_health_scan(
                scan1_id,
                tenant_id=tenant_id,
                client_factory=lambda _mapping: fake,
            )
            assert result1["status"] == "completed", result1
            assert result1["auto_fix"] == []

            with SessionLocal() as session:
                scan_row = session.get(HealthScan, scan1_id)
                assert scan_row.status == "completed"
                assert scan_row.base_commit_sha == initial_sha
                assert scan_row.stats["files_scanned"] >= 1
                assert scan_row.stats["findings_new"] >= 4
                assert "repository_health" in scan_row.stats["agents_completed"]
                findings = (
                    session.execute(
                        select(HealthFinding).where(
                            HealthFinding.mapping_id == mapping_id
                        )
                    )
                    .scalars()
                    .all()
                )
                by_rule = {item.rule_id: item for item in findings}
                assert "unused_import" in by_rule, sorted(by_rule)
                assert "bare_except" in by_rule
                assert "mutable_default" in by_rule
                assert "secret_aws_access_key" in by_rule
                assert "silent_except_pass" in by_rule
                unused = by_rule["unused_import"]
                assert unused.auto_fixable is True
                assert unused.status == "open"
                assert unused.file_path == "app/sample.py"
                secret_finding = by_rule["secret_aws_access_key"]
                secret_payload = json.dumps(secret_finding.evidence)
                assert "AKIAIOSFODNN7EXAMPLE" not in secret_payload
                assert "***REDACTED***" in secret_payload
                assert secret_finding.auto_fixable is False
                finding_ids = {
                    item.rule_id: item.finding_id for item in findings
                }
                secret_id = finding_ids["secret_aws_access_key"]
                unused_id = finding_ids["unused_import"]
                counts_after_scan1 = len(findings)
                audit_actions = {
                    row.action
                    for row in session.execute(
                        select(AuditLog).where(AuditLog.tenant_id == tenant_id)
                    )
                    .scalars()
                    .all()
                }
                assert "health.scan_requested" in audit_actions
                assert "health.scan_completed" in audit_actions
            print("scan      -> deterministic findings persisted with masked secrets")

            with patch(
                "app.agents.health.fixer.is_analysis_only", return_value=True
            ):
                blocked = open_fix_pr(
                    unused_id,
                    tenant_id,
                    actor="test-admin",
                    manual=True,
                    client_factory=lambda _mapping: fake,
                )
            assert blocked["status"] == "analysis_only", blocked
            assert fake.created_prs == {}

            fixed = open_fix_pr(
                unused_id,
                tenant_id,
                actor="test-admin",
                manual=True,
                client_factory=lambda _mapping: fake,
            )
            assert fixed["status"] == "ci_passed", fixed
            assert len(fake.created_prs) == 1
            pr = list(fake.created_prs.values())[0]
            assert pr["base"] == "main"
            assert pr["head"].startswith("opsflow/health-")
            assert "import os" not in fake.last_patched_content
            assert "import sys" in fake.last_patched_content
            assert "Human review is required" in pr["body"]
            assert "CI" in fake.updated_bodies[pr["number"]]

            with SessionLocal() as session:
                finding = session.get(HealthFinding, unused_id)
                assert finding.status == "pr_opened"
                assert finding.pr_number == pr["number"]
                assert finding.pr_url == pr["url"]
                assert finding.fix_status == "ci_passed"
                assert finding.ci_status == "passed"
                assert finding.branch_name == pr["head"]
                actions = {
                    row.action
                    for row in session.execute(
                        select(AuditLog).where(AuditLog.tenant_id == tenant_id)
                    )
                    .scalars()
                    .all()
                }
                assert "health.pr_opened" in actions
                assert "health.ci_passed" in actions

            again = open_fix_pr(
                unused_id,
                tenant_id,
                actor="test-admin",
                manual=True,
                client_factory=lambda _mapping: fake,
            )
            assert again["status"] == "pr_exists", again
            assert len(fake.created_prs) == 1
            print("fixer     -> analysis-only gate, validation/tests, Draft PR, dedupe OK")

            with SessionLocal() as session:
                mapping = session.get(RepositoryMapping, mapping_id)
                scan2 = create_health_scan(
                    session,
                    mapping,
                    trigger="manual",
                    requested_by="test-admin",
                    requested_agents=None,
                    use_llm=False,
                )
                scan2_id = scan2.scan_id
            result2 = run_health_scan(
                scan2_id,
                tenant_id=tenant_id,
                client_factory=lambda _mapping: fake,
            )
            assert result2["status"] == "completed", result2
            with SessionLocal() as session:
                findings = (
                    session.execute(
                        select(HealthFinding).where(
                            HealthFinding.mapping_id == mapping_id
                        )
                    )
                    .scalars()
                    .all()
                )
                assert len(findings) == counts_after_scan1
                assert (
                    session.execute(
                        select(HealthScan).where(HealthScan.scan_id == scan2_id)
                    ).scalar_one().stats["findings_new"]
                    == 0
                )
            print("rescan    -> fingerprint dedupe keeps canonical findings")

            new_sha = _commit(
                root,
                {
                    "app/sample.py": (
                        "import os\n"
                        "import sys\n"
                        "from typing import Optional\n"
                        "\n"
                        "def risky(items=[]):\n"
                        "    try:\n"
                        "        return sys.version, Optional[int], items\n"
                        "    except:\n"
                        "        pass\n"
                        "\n"
                        "def leaked():\n"
                        "    return 'removed'\n"
                    )
                },
                "remove secret",
            )
            fake.branch_sha = new_sha
            with SessionLocal() as session:
                mapping = session.get(RepositoryMapping, mapping_id)
                scan3 = create_health_scan(
                    session,
                    mapping,
                    trigger="manual",
                    requested_by="test-admin",
                    requested_agents=None,
                    use_llm=False,
                )
                scan3_id = scan3.scan_id
            result3 = run_health_scan(
                scan3_id,
                tenant_id=tenant_id,
                client_factory=lambda _mapping: fake,
            )
            assert result3["status"] == "completed", result3
            assert result3["stats"]["findings_resolved"] >= 1
            with SessionLocal() as session:
                secret_row = session.get(HealthFinding, secret_id)
                unused_row = session.get(HealthFinding, unused_id)
                assert secret_row.status == "resolved"
                assert secret_row.resolved_at is not None
                assert unused_row.status == "pr_opened"
                assert unused_row.finding_id == unused_id
            print("lifecycle -> removed finding auto-resolved, existing one retained")

            auto_sha = _commit(
                root,
                {
                    "app/extra.py": "import json\nprint('hello')\n",
                },
                "add unused import file",
            )
            fake.branch_sha = auto_sha
            with SessionLocal() as session:
                mapping = session.get(RepositoryMapping, mapping_id)
                mapping.health_auto_fix_enabled = True
                session.commit()
                scan4 = create_health_scan(
                    session,
                    mapping,
                    trigger="manual",
                    requested_by="test-admin",
                    requested_agents=["repository_health"],
                    use_llm=False,
                )
                scan4_id = scan4.scan_id
            result4 = run_health_scan(
                scan4_id,
                tenant_id=tenant_id,
                client_factory=lambda _mapping: fake,
            )
            assert result4["status"] == "completed", result4
            assert result4["auto_fix"], "auto fix should run when enabled"
            assert any(
                item.get("status") in {"ci_passed", "pr_opened"} for item in result4["auto_fix"]
            ), result4["auto_fix"]
            with SessionLocal() as session:
                extra = (
                    session.execute(
                        select(HealthFinding).where(
                            HealthFinding.mapping_id == mapping_id,
                            HealthFinding.file_path == "app/extra.py",
                            HealthFinding.rule_id == "unused_import",
                        )
                    )
                    .scalars()
                    .first()
                )
                assert extra is not None
                assert extra.status == "pr_opened"
                assert extra.pr_number is not None
            print("auto-fix  -> bounded Draft PR created when project opts in")

            # CI failure path closes the Draft PR and records the failure.
            ci_fail_sha = _commit(
                root,
                {"app/extra2.py": "import math\nprint('hi')\n"},
                "add second unused import file",
            )
            fake.branch_sha = ci_fail_sha
            fake.checks_status = "failed"
            with SessionLocal() as session:
                mapping = session.get(RepositoryMapping, mapping_id)
                scan5 = create_health_scan(
                    session,
                    mapping,
                    trigger="manual",
                    requested_by="test-admin",
                    requested_agents=["repository_health"],
                    use_llm=False,
                )
                scan5_id = scan5.scan_id
            result5 = run_health_scan(
                scan5_id,
                tenant_id=tenant_id,
                client_factory=lambda _mapping: fake,
            )
            assert result5["status"] == "completed", result5
            failed_fixes = [
                item for item in result5["auto_fix"] if item.get("status") == "ci_failed"
            ]
            assert failed_fixes, result5["auto_fix"]
            with SessionLocal() as session:
                extra2 = (
                    session.execute(
                        select(HealthFinding).where(
                            HealthFinding.mapping_id == mapping_id,
                            HealthFinding.file_path == "app/extra2.py",
                            HealthFinding.rule_id == "unused_import",
                        )
                    )
                    .scalars()
                    .first()
                )
                assert extra2 is not None
                assert extra2.status == "pr_opened"
                assert extra2.ci_status == "failed"
                assert extra2.fix_status == "ci_failed"
                assert extra2.pr_state == "closed"
                assert extra2.pr_number in fake.closed_prs
                audit_actions = {
                    row.action
                    for row in session.execute(
                        select(AuditLog).where(AuditLog.tenant_id == tenant_id)
                    )
                    .scalars()
                    .all()
                }
                assert "health.pr_closed_ci_failed" in audit_actions
            fake.checks_status = "passed"
            print("ci-fail   -> failed CI closes Draft PR and records ci_failed")

            with patch(
                "app.agents.health.worker._enabled_mapping_refs",
                return_value=[(tenant_id, mapping_id)],
            ), patch(
                "app.agents.health.worker.run_health_scan",
                return_value={"status": "completed", "scan_id": "fake"},
            ) as fake_run, patch(
                "app.agents.health.worker.log"
            ):
                with SessionLocal() as session:
                    mapping = session.get(RepositoryMapping, mapping_id)
                    mapping.last_health_scan_at = None
                    mapping.health_scan_enabled = True
                    session.commit()
                scheduled = run_scheduled_scans(inline=True)
                assert len(scheduled) == 1, scheduled
                assert scheduled[0]["status"] == "completed"
                assert fake_run.called
            print("scheduler -> due project scan created and dispatched")
        finally:
            _cleanup_tenant(tenant_id)
            settings.health_agent_enabled = originals[0]
            settings.health_llm_enabled = originals[1]
            settings.code_fix_enabled = originals[2]
            settings.code_fix_analysis_only = originals[3]


def check_api_and_webhook() -> None:
    originals = (
        settings.health_agent_enabled,
        settings.health_webhook_secret,
        settings.health_llm_enabled,
        settings.code_fix_enabled,
        settings.code_fix_analysis_only,
    )
    settings.health_agent_enabled = True
    settings.health_webhook_secret = "health-webhook-test-secret"
    settings.health_llm_enabled = False
    settings.code_fix_enabled = True
    settings.code_fix_analysis_only = False

    other_tenant = f"health-other-{uuid.uuid4().hex[:8]}"
    other_mapping_id = uuid.uuid4()
    mapping_id = uuid.uuid4()
    scan_id = uuid.uuid4()
    finding_id = uuid.uuid4()
    stale_scan_id = uuid.uuid4()
    service_name = f"health-api-{uuid.uuid4().hex[:8]}"
    repo_name = f"Example/HealthApi-{uuid.uuid4().hex[:8]}"
    client = TestClient(app, raise_server_exceptions=False)
    switch_reason = f"health-switch-test-{uuid.uuid4().hex[:8]}"
    previous_switch = None
    with SessionLocal() as session:
        existing_switch = session.get(
            TenantSetting, ("retriva", "health_agent.enabled")
        )
        if existing_switch is not None and isinstance(existing_switch.value, dict):
            previous_switch = dict(existing_switch.value)

    with SessionLocal() as session:
        existing_tenant = session.get(Tenant, "retriva")
        if existing_tenant is None:
            session.add(
                Tenant(
                    tenant_id="retriva",
                    name="Retriva AI",
                    slug="retriva",
                )
            )
            session.flush()
        session.add(
            Tenant(
                tenant_id=other_tenant,
                name=f"Other {other_tenant}",
                slug=other_tenant,
            )
        )
        session.flush()
        session.add_all(
            [
                RepositoryMapping(
                    mapping_id=mapping_id,
                    tenant_id="retriva",
                    service=service_name,
                    repo_full_name=repo_name,
                    target_branch="main",
                    enabled=True,
                    health_scan_enabled=True,
                    health_auto_fix_enabled=False,
                    health_severity_threshold="low",
                    health_scan_interval_minutes=60,
                ),
                RepositoryMapping(
                    mapping_id=other_mapping_id,
                    tenant_id=other_tenant,
                    service=f"{service_name}-other",
                    repo_full_name=f"example/{other_tenant}",
                    target_branch="main",
                    enabled=True,
                    health_scan_enabled=True,
                ),
            ]
        )
        session.flush()
        session.add(
            HealthScan(
                scan_id=scan_id,
                tenant_id="retriva",
                mapping_id=mapping_id,
                trigger="manual",
                status="completed",
                requested_by="dev-admin",
                requested_agents=["repository_health"],
                base_branch="main",
                base_commit_sha="a" * 40,
                scanner_version="multi-agent-v1",
                stats={"findings_total": 1, "files_scanned": 2},
            )
        )
        session.flush()
        session.add(
            HealthFinding(
                finding_id=finding_id,
                tenant_id="retriva",
                mapping_id=mapping_id,
                last_scan_id=scan_id,
                fingerprint="f" * 64,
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
                title="Unused import 'os'",
                explanation="Import os is unused.",
                evidence={"excerpt": "import os", "lineno": 1, "alias_name": "os", "asname": None, "import_kind": "import", "discriminator": "os"},
                suggested_fix="Remove the unused import 'os'.",
            )
        )
        session.commit()

    try:
        me = client.get("/api/v1/auth/me")
        assert me.status_code == 200, me.text
        assert me.json()["tenant_id"] == "retriva"

        agents = client.get("/api/v1/repository-health/agents")
        assert agents.status_code == 200, agents.text
        names = {item["name"] for item in agents.json()}
        assert {"repository_health", "security_review", "dependency_audit", "test_gap"} <= names

        status_resp = client.get(
            f"/api/v1/repository-health/status?mapping_id={mapping_id}"
        )
        assert status_resp.status_code == 200, status_resp.text
        assert status_resp.json()["enabled"] is True

        switch_off = client.put(
            "/api/v1/repository-health/settings",
            json={"enabled": False, "reason": switch_reason},
        )
        assert switch_off.status_code == 200, switch_off.text
        assert switch_off.json()["enabled"] is False
        disabled_scan = client.post(
            "/api/v1/repository-health/scans",
            json={"mapping_id": str(mapping_id)},
        )
        assert disabled_scan.status_code == 409, disabled_scan.text
        switch_on = client.put(
            "/api/v1/repository-health/settings",
            json={"enabled": True, "reason": switch_reason},
        )
        assert switch_on.status_code == 200, switch_on.text
        assert switch_on.json()["enabled"] is True

        with patch("api.services.repository_health.enqueue_health_scan") as fake_enqueue:
            queued = client.post(
                "/api/v1/repository-health/scans",
                json={
                    "mapping_id": str(mapping_id),
                    "agents": ["repository_health"],
                    "use_llm": False,
                },
            )
            assert queued.status_code == 202, queued.text
            queued_body = queued.json()
            assert queued_body["status"] == "queued"
            assert queued_body["requested_agents"] == ["repository_health"]
            assert fake_enqueue.call_count == 1
            duplicate = client.post(
                "/api/v1/repository-health/scans",
                json={"mapping_id": str(mapping_id)},
            )
            assert duplicate.status_code == 202, duplicate.text
            assert duplicate.json()["scan_id"] == queued_body["scan_id"]
            assert fake_enqueue.call_count == 1
            unknown_agent = client.post(
                "/api/v1/repository-health/scans",
                json={"mapping_id": str(mapping_id), "agents": ["nope"]},
            )
            assert unknown_agent.status_code == 422, unknown_agent.text
            try:
                queued_scan_id = uuid.UUID(queued_body["scan_id"])
            except ValueError:
                raise AssertionError(queued_body)

        scans = client.get(f"/api/v1/repository-health/scans?mapping_id={mapping_id}")
        assert scans.status_code == 200, scans.text
        assert any(item["scan_id"] == str(queued_scan_id) for item in scans.json())

        findings = client.get(
            f"/api/v1/repository-health/findings?mapping_id={mapping_id}"
        )
        assert findings.status_code == 200, findings.text
        assert findings.json()["total"] == 1
        assert findings.json()["items"][0]["finding_id"] == str(finding_id)

        detail = client.get(f"/api/v1/repository-health/scans/{scan_id}")
        assert detail.status_code == 200, detail.text
        assert len(detail.json()["findings"]) == 1
        sarif = client.get(f"/api/v1/repository-health/scans/{scan_id}/sarif")
        assert sarif.status_code == 200, sarif.text
        sarif_body = sarif.json()
        assert sarif_body["version"] == "2.1.0"
        assert sarif_body["runs"][0]["results"][0]["ruleId"] == "unused_import"
        assert sarif_body["runs"][0]["results"][0]["level"] == "note"

        summary = client.get(f"/api/v1/repository-health/summary?mapping_id={mapping_id}")
        assert summary.status_code == 200, summary.text
        assert summary.json()["open_findings"] == 1
        assert summary.json()["auto_fixable_findings"] == 1
        assert any(
            item["mapping_id"] == str(mapping_id)
            for item in summary.json()["projects"]
        )

        cross_summary = client.get(
            f"/api/v1/repository-health/summary?mapping_id={other_mapping_id}"
        )
        assert cross_summary.status_code == 404, cross_summary.text
        cross_findings = client.get(
            f"/api/v1/repository-health/findings?mapping_id={other_mapping_id}"
        )
        assert cross_findings.status_code == 200
        assert cross_findings.json()["total"] == 0

        ignored = client.post(
            f"/api/v1/repository-health/findings/{finding_id}/ignore",
            json={"reason": "accepted risk"},
        )
        assert ignored.status_code == 200, ignored.text
        assert ignored.json()["status"] == "ignored"
        reopened = client.post(
            f"/api/v1/repository-health/findings/{finding_id}/reopen",
            json={},
        )
        assert reopened.status_code == 200, reopened.text
        assert reopened.json()["status"] == "open"
        feedback = client.post(
            f"/api/v1/repository-health/findings/{finding_id}/feedback",
            json={"decision": "accepted", "note": "useful finding"},
        )
        assert feedback.status_code == 200, feedback.text
        assert feedback.json()["feedback"]["decision"] == "accepted"
        false_positive = client.post(
            f"/api/v1/repository-health/findings/{finding_id}/feedback",
            json={"decision": "false_positive", "note": "not real"},
        )
        assert false_positive.status_code == 200, false_positive.text
        assert false_positive.json()["status"] == "ignored"

        with patch(
            "api.services.repository_health.open_fix_pr",
            return_value={
                "status": "pr_opened",
                "finding_id": str(finding_id),
                "pr_number": 77,
                "pr_url": "https://github.com/example/repo/pull/77",
            },
        ) as fake_fix:
            # Reopen before requesting a Draft PR because false_positive closed it.
            assert client.post(
                f"/api/v1/repository-health/findings/{finding_id}/reopen", json={}
            ).status_code == 200
            draft = client.post(
                f"/api/v1/repository-health/findings/{finding_id}/draft-pr", json={}
            )
            assert draft.status_code == 200, draft.text
            assert draft.json()["pr_number"] == 77
            assert fake_fix.called

        with SessionLocal() as session:
            active_scan = session.get(HealthScan, queued_scan_id)
            if active_scan is not None:
                active_scan.status = "completed"
                session.commit()

        with patch("api.services.repository_health.enqueue_health_scan") as fake_enqueue:
            payload = {
                "ref": "refs/heads/main",
                "repository": {"full_name": repo_name},
            }
            body = json.dumps(payload).encode("utf-8")
            http_client = TestClient(app, raise_server_exceptions=False)
            invalid = http_client.post(
                "/api/v1/webhooks/github",
                content=body,
                headers={
                    "X-GitHub-Event": "push",
                    "X-Hub-Signature-256": "sha256=deadbeef",
                    "Content-Type": "application/json",
                },
            )
            assert invalid.status_code == 401, invalid.text
            valid = http_client.post(
                "/api/v1/webhooks/github",
                content=body,
                headers={
                    "X-GitHub-Event": "push",
                    "X-Hub-Signature-256": sign_payload(
                        settings.health_webhook_secret, body
                    ),
                    "Content-Type": "application/json",
                },
            )
            assert valid.status_code == 202, valid.text
            valid_body = valid.json()
            assert valid_body["status"] == "accepted"
            assert valid_body["queued"] >= 1, valid_body
            assert fake_enqueue.called
            ping_body = b"{}"
            ping = http_client.post(
                "/api/v1/webhooks/github",
                content=ping_body,
                headers={
                    "X-GitHub-Event": "ping",
                    "X-Hub-Signature-256": sign_payload(
                        settings.health_webhook_secret, ping_body
                    ),
                },
            )
            assert ping.status_code == 202, ping.text
            assert ping.json()["status"] == "pong"
        print("api       -> scans/findings/summary/SARIF/actions + RBAC/tenant scope OK")
        print("webhook   -> HMAC verification and push dispatch OK")
    finally:
        _cleanup_retriva_mapping(mapping_id)
        _cleanup_tenant(other_tenant)
        with SessionLocal() as session:
            session.execute(
                delete(AuditLog).where(
                    AuditLog.tenant_id == "retriva",
                    AuditLog.action == "settings.health_switch_updated",
                    AuditLog.details["reason"].astext == switch_reason,
                )
            )
            current_switch = session.get(
                TenantSetting, ("retriva", "health_agent.enabled")
            )
            if previous_switch is None:
                if current_switch is not None:
                    session.delete(current_switch)
            elif current_switch is not None:
                current_switch.value = previous_switch
            session.commit()
        settings.health_agent_enabled = originals[0]
        settings.health_webhook_secret = originals[1]
        settings.health_llm_enabled = originals[2]
        settings.code_fix_enabled = originals[3]
        settings.code_fix_analysis_only = originals[4]


def main() -> None:
    check_service_scan_and_fixer()
    check_api_and_webhook()
    print("repository health integration checks passed")


if __name__ == "__main__":
    main()
