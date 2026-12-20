from __future__ import annotations

import json
import subprocess
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from app.agents.health.fixers import (
    FixerError,
    apply_deterministic_fix,
    fix_unused_import,
)
from app.agents.health.llm import review_file_with_llm
from app.agents.health.scanners.dependencies import scan_dependencies
from app.agents.health.scanners.python_ast import (
    scan_python_bug_risks,
    scan_unused_imports,
)
from app.agents.health.scanners.secrets import (
    diff_added_lines_contain_secret,
    line_has_secret,
    scan_secrets,
)
from app.agents.health.scanners.security import scan_security
from app.agents.health.scanners.tests import scan_test_gaps
from app.agents.runtime.contracts import SourceFile
from app.agents.runtime.fingerprints import fingerprint_for
from app.agents.runtime.registry import (
    AgentRegistry,
    get_registry,
    register_builtin_agents,
)
from app.agents.runtime.snapshot import (
    build_snapshot,
    parse_excluded_paths,
)
from app.config import settings
from integrations.notifications import send_gmail_health_event


def _source(path: str, content: str) -> SourceFile:
    return SourceFile(path=path, content=content)


def check_registry() -> None:
    registry = AgentRegistry()
    register_builtin_agents(registry)
    names = registry.names()
    for expected in (
        "repository_health",
        "security_review",
        "dependency_audit",
        "test_gap",
    ):
        assert expected in names, names
        spec = registry.get(expected)
        assert spec.version
        assert spec.description
    assert registry.get("repository_health").supports_llm is True
    assert registry.get("security_review").supports_llm is False
    try:
        registry.get("missing_agent")
    except KeyError:
        pass
    else:
        raise AssertionError("unknown agent did not raise")
    assert "repository_health" in get_registry().names()
    print("registry  -> built-in agents registered, unknown agent rejected")


def check_unused_imports_and_fixers() -> None:
    content = (
        "import os\n"
        "import sys\n"
        "from typing import List, Optional, Dict\n"
        "\n"
        "def f(items):\n"
        "    return sys.version, Optional[int], Dict\n"
    )
    source = _source("app/sample.py", content)
    findings = scan_unused_imports([source])
    by_name = {item.evidence_data["bound_name"]: item for item in findings}
    assert set(by_name) == {"os", "List"}, by_name
    assert all(item.rule_id == "unused_import" for item in findings)
    assert all(item.auto_fixable for item in findings)
    assert by_name["os"].category == "unused_code"
    assert by_name["os"].severity == "low"

    updated = apply_deterministic_fix(
        "unused_import", content, by_name["os"].evidence_data
    )
    assert "import os" not in updated
    assert "import sys" in updated
    assert "from typing import List, Optional, Dict" in updated
    compile(updated, "sample.py", "exec")

    updated_list = apply_deterministic_fix(
        "unused_import", content, by_name["List"].evidence_data
    )
    assert "from typing import Optional, Dict" in updated_list
    assert "List" not in updated_list.split("\n")[2]
    compile(updated_list, "sample.py", "exec")

    multiline = (
        "from typing import (\n"
        "    List,\n"
        "    Optional,\n"
        ")\n"
        "\n"
        "x: Optional[int] = None\n"
    )
    multiline_findings = scan_unused_imports([_source("app/multi.py", multiline)])
    assert len(multiline_findings) == 1
    assert multiline_findings[0].evidence_data["bound_name"] == "List"
    fixed_multi = apply_deterministic_fix(
        "unused_import", multiline, multiline_findings[0].evidence_data
    )
    assert fixed_multi == "from typing import Optional\n\nx: Optional[int] = None\n"
    compile(fixed_multi, "multi.py", "exec")

    noqa = scan_unused_imports([_source("app/n.py", "import os  # noqa: F401\n")])
    assert noqa == []
    init = scan_unused_imports([_source("pkg/__init__.py", "import os\n")])
    assert init == []
    future = scan_unused_imports(
        [
            _source(
                "app/future.py",
                "from __future__ import annotations\n"
                "from typing import List\n\n"
                "def f(x: 'List[int]') -> None:\n"
                "    return None\n",
            )
        ]
    )
    assert future == []

    try:
        apply_deterministic_fix("secret_assignment", content, {})
    except FixerError:
        pass
    else:
        raise AssertionError("non-allowlisted rule was fixed")
    try:
        fix_unused_import(
            "import os; x = 1\n",
            {"lineno": 1, "alias_name": "os", "asname": None, "import_kind": "import"},
        )
    except FixerError:
        pass
    else:
        raise AssertionError("shared-line import fix should fail closed")
    print("unused    -> import detection, noqa/init handling, deterministic fixers OK")


def check_bug_risks() -> None:
    content = (
        "def f(x=[]):\n"
        "    try:\n"
        "        return x\n"
        "    except:\n"
        "        pass\n"
    )
    findings = scan_python_bug_risks([_source("app/bugs.py", content)])
    rules = {item.rule_id for item in findings}
    assert rules == {"mutable_default", "bare_except", "silent_except_pass"}, rules
    assert all(item.category == "bug_risk" for item in findings)
    assert all(item.auto_fixable is False for item in findings)
    print("bug risks -> bare except, swallowed exception, mutable default OK")


def check_secrets() -> None:
    aws_key = "AKIAIOSFODNN7EXAMPLE"
    generic = "supersecretvalue123"
    github_token = "ghp_" + "a" * 36
    content = (
        f'aws_key = "{aws_key}"\n'
        f'password = "{generic}"\n'
        f'github = "{github_token}"\n'
        'password = "changeme"\n'
        'api_key = os.getenv("API_KEY")\n'
    )
    findings = scan_secrets([_source("app/config.py", content)])
    rules = {item.rule_id for item in findings}
    assert rules == {
        "secret_aws_access_key",
        "secret_assignment",
        "secret_github_token",
    }, rules
    rendered = repr(findings)
    for raw in (aws_key, generic, github_token):
        assert raw not in rendered, f"raw secret leaked in finding: {raw}"
    assert all(item.auto_fixable is False for item in findings)
    assert all(item.category == "secret" for item in findings)
    for item in findings:
        excerpt = str((item.evidence_data or {}).get("excerpt") or "")
        assert "***REDACTED***" in excerpt
        assert generic not in excerpt and aws_key not in excerpt and github_token not in excerpt

    assert line_has_secret('password = "changeme"') is False
    assert line_has_secret('password = "real-secret-value"') is True
    assert diff_added_lines_contain_secret(f'+password = "{generic}"\n') is True
    assert diff_added_lines_contain_secret(f'-password = "{generic}"\n') is False
    print("secrets   -> detection + masking + placeholder filtering OK")


def check_security() -> None:
    content = (
        "import hashlib\n"
        "import os\n"
        "import pickle\n"
        "import requests\n"
        "import subprocess\n"
        "import yaml\n"
        "\n"
        "def f(x, cursor):\n"
        "    eval(x)\n"
        "    os.system(x)\n"
        "    subprocess.run(x, shell=True)\n"
        "    yaml.load(x)\n"
        "    yaml.safe_load(x)\n"
        "    requests.get('https://example.com', verify=False)\n"
        "    hashlib.md5(b'x')\n"
        "    hashlib.new('md5')\n"
        "    pickle.loads(x)\n"
        "    app.run(debug=True)\n"
        "    cursor.execute(f'SELECT * FROM users WHERE id = {x}')\n"
    )
    findings = scan_security([_source("app/security.py", content)])
    rules = {item.rule_id for item in findings}
    expected = {
        "eval_exec",
        "os_command_execution",
        "subprocess_shell_true",
        "unsafe_yaml_load",
        "requests_verify_false",
        "weak_hash",
        "unsafe_pickle_load",
        "debug_mode_enabled",
        "sql_string_interpolation",
    }
    assert expected <= rules, rules
    assert all(item.category == "security" for item in findings)
    assert all(item.source == "deterministic" for item in findings)
    assert len([item for item in findings if item.rule_id == "unsafe_yaml_load"]) == 1
    print("security  -> static security rules and safe-yaml exclusion OK")


def check_dependencies() -> None:
    requirements = _source(
        "requirements.txt",
        "# deps\n"
        "requests==2.32.3\n"
        "flask\n"
        "--trusted-host pypi.example.com\n"
        "--index-url http://pypi.example.com/simple\n"
        "git+http://github.com/x/y.git\n",
    )
    package_json = _source(
        "ui/package.json",
        json.dumps(
            {
                "dependencies": {
                    "left-pad": "*",
                    "bad-dep": "http://example.com/bad.tgz",
                    "good": "^1.2.3",
                }
            },
            indent=2,
        ),
    )
    dockerfile = _source(
        "Dockerfile",
        "FROM python:latest\nFROM alpine:3.20\n",
    )
    findings = scan_dependencies([requirements, package_json, dockerfile])
    rules = {item.rule_id for item in findings}
    assert {
        "dependency_unpinned",
        "dependency_trusted_host",
        "dependency_insecure_index",
        "dependency_insecure_url",
        "dependency_wildcard",
        "docker_base_unpinned",
    } <= rules, rules
    assert any(item.rule_id == "dependency_unpinned" and "flask" in item.title for item in findings)
    unpinned = [item for item in findings if item.rule_id == "dependency_unpinned"]
    assert len(unpinned) == 1, unpinned
    docker = [item for item in findings if item.rule_id == "docker_base_unpinned"]
    assert len(docker) == 1, docker
    print("deps      -> requirements/package.json/Dockerfile heuristics OK")


def check_test_gaps() -> None:
    files = [
        _source(
            "app/service.py",
            "def compute(value):\n    return value + 1\n",
        ),
        _source(
            "app/covered.py",
            "def covered_function():\n    return 1\n",
        ),
        _source(
            "tests/test_covered.py",
            "from app.covered import covered_function\n\n"
            "def test_covered():\n"
            "    assert covered_function() == 1\n",
        ),
        _source(
            "tests/test_other.py",
            "import pytest\n\n"
            "@pytest.mark.skip(reason='later')\n"
            "def test_skipped():\n"
            "    assert True\n",
        ),
    ]
    findings = scan_test_gaps(files)
    missing = [item for item in findings if item.rule_id == "missing_tests"]
    skipped = [item for item in findings if item.rule_id == "skipped_test"]
    assert [item.file_path for item in missing] == ["app/service.py"], missing
    assert len(skipped) == 1 and skipped[0].file_path == "tests/test_other.py"
    print("tests     -> missing test heuristic and skipped-test detection OK")


def check_fingerprints() -> None:
    fp1 = fingerprint_for(
        agent="repository_health",
        rule_id="unused_import",
        file_path="./app\\sample.py",
        evidence="import   os",
        discriminator="os",
    )
    fp2 = fingerprint_for(
        agent="repository_health",
        rule_id="unused_import",
        file_path="app/sample.py",
        evidence="import os",
        discriminator="os",
    )
    fp3 = fingerprint_for(
        agent="repository_health",
        rule_id="unused_import",
        file_path="app/sample.py",
        evidence="import sys",
        discriminator="sys",
    )
    assert fp1 == fp2
    assert fp1 != fp3
    assert len(fp1) == 64
    print("fingerprint -> path/whitespace normalization and stable dedupe key OK")


def check_snapshot() -> None:
    class FakeGitHub:
        def get_branch_sha(self, branch: str) -> str:
            assert branch == "main"
            return "abc123"

        def get_tree(self, sha: str, *, recursive: bool = True) -> dict:
            assert sha == "abc123" and recursive is True
            return {
                "truncated": False,
                "tree": [
                    {"path": "app/main.py", "type": "blob", "mode": "100644", "sha": "b1", "size": 20},
                    {"path": "app/skip.py", "type": "blob", "mode": "100644", "sha": "b2", "size": 20},
                    {"path": "vendor/lib.py", "type": "blob", "mode": "100644", "sha": "b3", "size": 20},
                    {"path": "app/big.py", "type": "blob", "mode": "100644", "sha": "b4", "size": 100000},
                    {"path": "tests/test_main.py", "type": "blob", "mode": "100644", "sha": "b5", "size": 20},
                    {"path": "README.md", "type": "blob", "mode": "100644", "sha": "b6", "size": 20},
                    {"path": "app/link.py", "type": "blob", "mode": "120000", "sha": "b7", "size": 5},
                ],
            }

        def get_blob(self, sha: str) -> tuple[str, str]:
            return (f"# content for {sha}\n", sha)

    snapshot = build_snapshot(
        FakeGitHub(),
        repo_full_name="example/repo",
        branch="main",
        max_files=10,
        max_file_bytes=1024,
        excluded_paths=["app/skip.py"],
        prefer_local=False,
    )
    assert snapshot.commit_sha == "abc123"
    assert snapshot.source == "github_api"
    paths = [item.path for item in snapshot.files]
    assert paths == ["README.md", "app/main.py", "tests/test_main.py"], paths
    assert snapshot.skipped_reasons.get("skipped_directory", 0) == 1
    assert snapshot.skipped_reasons.get("too_large", 0) == 1
    assert snapshot.skipped_reasons.get("excluded_by_pattern", 0) == 1
    assert snapshot.skipped_reasons.get("symlink", 0) == 1
    assert parse_excluded_paths("vendor/, tests/fixtures/\n*.gen.py") == [
        "vendor",
        "tests/fixtures",
        "*.gen.py",
    ]

    with tempfile.TemporaryDirectory(prefix="opsflow-health-local-") as tmp:
        root = Path(tmp)
        subprocess.run(["git", "init", "-q"], cwd=root, check=True)
        subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=root, check=True)
        subprocess.run(["git", "config", "user.name", "Test"], cwd=root, check=True)
        (root / "app").mkdir()
        (root / "app" / "main.py").write_text("print('local')\n", encoding="utf-8")
        subprocess.run(["git", "add", "."], cwd=root, check=True)
        subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=root, check=True)
        sha = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=root,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()

        class LocalClient:
            def get_branch_sha(self, branch: str) -> str:
                return sha

            def get_tree(self, *_args, **_kwargs):
                raise AssertionError("local snapshot should not call GitHub tree API")

        local = build_snapshot(
            LocalClient(),
            repo_full_name="example/repo",
            branch="main",
            local_repo_root=str(root),
            max_files=10,
            max_file_bytes=1024,
        )
        assert local.source == "local_git"
        assert local.commit_sha == sha
        assert [item.path for item in local.files] == ["app/main.py"]
        assert local.files[0].content == "print('local')\n"
    print("snapshot  -> GitHub filtering/caps + local git snapshot OK")


def check_llm_review() -> None:
    originals = (
        settings.llm_max_retries,
        settings.llm_retry_base_delay_seconds,
        settings.llm_retry_max_delay_seconds,
        settings.llm_retry_backoff_multiplier,
    )
    settings.llm_max_retries = 1
    settings.llm_retry_base_delay_seconds = 0.0
    settings.llm_retry_max_delay_seconds = 0.0
    settings.llm_retry_backoff_multiplier = 2.0
    try:
        secret = "supersecretvalue123"
        content = (
            f'password = "{secret}"\n'
            "\n"
            "def divide(x):\n"
            "    return 1 / x\n"
        )
        source = SourceFile(path="app/sample.py", content=content, blob_sha="sha-1")
        calls: list[list[dict]] = []

        def fake_invoke(attempt: int, messages: list[dict]) -> str:
            calls.append(messages)
            return json.dumps(
                {
                    "findings": [
                        {
                            "rule_id": "division_risk",
                            "category": "bug_risk",
                            "severity": "medium",
                            "confidence": 0.8,
                            "file_path": "app/sample.py",
                            "line_start": 4,
                            "line_end": 4,
                            "title": "Division by zero risk",
                            "explanation": "x may be zero.",
                            "evidence": "return 1 / x",
                            "suggested_fix": "Validate x before dividing.",
                            "auto_fixable": False,
                        },
                        {
                            "rule_id": "fabricated_issue",
                            "category": "bug_risk",
                            "severity": "high",
                            "confidence": 0.9,
                            "file_path": "app/sample.py",
                            "line_start": 1,
                            "line_end": 1,
                            "title": "Fabricated",
                            "explanation": "Not really in file.",
                            "evidence": "this text is not in the file",
                            "suggested_fix": "",
                            "auto_fixable": False,
                        },
                    ]
                }
            )

        drafts = review_file_with_llm(source, invoke=fake_invoke)
        assert len(drafts) == 1, drafts
        draft = drafts[0]
        assert draft.rule_id == "llm_division_risk"
        assert draft.source == "llm"
        assert draft.agent == "repository_health"
        assert draft.auto_fixable is False
        assert draft.evidence == "return 1 / x"
        prompt_dump = json.dumps(calls)
        assert secret not in prompt_dump, "secret was not redacted before LLM call"
        assert "***REDACTED***" in prompt_dump

        # Invalid JSON is retried through the guardrail layer.
        retry_calls: list[int] = []

        def flaky_invoke(attempt: int, messages: list[dict]) -> str:
            retry_calls.append(attempt)
            if len(retry_calls) == 1:
                return "not valid json"
            return json.dumps({"findings": []})

        empty = review_file_with_llm(source, invoke=flaky_invoke)
        assert empty == []
        assert len(retry_calls) == 2
    finally:
        (
            settings.llm_max_retries,
            settings.llm_retry_base_delay_seconds,
            settings.llm_retry_max_delay_seconds,
            settings.llm_retry_backoff_multiplier,
        ) = originals
    print("llm       -> strict schema, redaction, evidence validation, retry OK")


def check_health_notifications() -> None:
    originals = (
        settings.smtp_email,
        settings.smtp_app_password,
        settings.manager_email,
        settings.notification_timeout_seconds,
    )
    settings.smtp_email = "opsflow@example.com"
    settings.smtp_app_password = "app-password"
    settings.manager_email = "manager@example.com"
    settings.notification_timeout_seconds = 1.0
    sent: list[str] = []

    class FakeSMTP:
        def __init__(self, *_args, **_kwargs) -> None:
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def starttls(self) -> None:
            pass

        def login(self, *_args) -> None:
            pass

        def send_message(self, message) -> None:
            sent.append(message.get_content())

    finding = SimpleNamespace(
        finding_id="finding-1",
        rule_id="unused_import",
        severity="low",
        title="Unused import 'os'",
        file_path="app/sample.py",
        line_start=1,
        pr_number=12,
        pr_url="https://github.com/example/repo/pull/12",
        ci_status="pending",
        evidence={"excerpt": "import os"},
    )
    try:
        with patch("integrations.notifications.smtplib.SMTP", FakeSMTP):
            result = send_gmail_health_event(
                event="pr_created", finding=finding, service_name="sample-service"
            )
            assert result.ok is True, result
            assert sent, "notification body was not sent"
            body = sent[0]
            assert "sample-service" in body
            assert "Draft PR #12" in body
            assert "Human review" in body
            assert "import os" in body
    finally:
        (
            settings.smtp_email,
            settings.smtp_app_password,
            settings.manager_email,
            settings.notification_timeout_seconds,
        ) = originals
    print("notify    -> optional health email notification content OK")


def main() -> None:
    check_registry()
    check_unused_imports_and_fixers()
    check_bug_risks()
    check_secrets()
    check_security()
    check_dependencies()
    check_test_gaps()
    check_fingerprints()
    check_snapshot()
    check_llm_review()
    check_health_notifications()
    print("repository health scanner checks passed")


if __name__ == "__main__":
    main()
