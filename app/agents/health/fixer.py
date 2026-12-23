from __future__ import annotations

import difflib
import json
import shutil
import subprocess
import sys
import tempfile
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from app.agents.health.fixers import (
    AUTO_FIX_RULES,
    FixerError,
    apply_deterministic_fix,
)
from app.agents.health.scanners.secrets import diff_added_lines_contain_secret
from app.agents.runtime.kill_switch import (
    effective_health_enabled,
    health_auto_fix_enabled,
    health_platform_kill_switch_active,
)
from app.agents.runtime.memory import schedule_health_finding_memory
from app.code_fix.kill_switch import is_analysis_only, platform_kill_switch_active
from app.code_fix.test_runner import ProjectTestResult, run_project_tests
from app.config import settings
from db.models import AuditLog, HealthFinding, RepositoryMapping, Tenant
from db.session import SessionLocal
from db.tenant_context import set_tenant_context
from integrations.github_app import GitHubAppClient, GitHubAppError
from observability.logging import get_logger
from observability.tracing import set_span_attributes, span

log = get_logger(stage="agents.health.fixer")


@dataclass
class HealthPatchValidation:
    ok: bool
    errors: list[str] = field(default_factory=list)
    added_lines: int = 0
    removed_lines: int = 0


def required_checks() -> tuple[str, ...]:
    raw = (settings.health_required_checks or "").strip()
    if not raw:
        return ()
    return tuple(item.strip() for item in raw.split(",") if item.strip())


def _diff_counts(diff: str) -> tuple[int, int]:
    added = 0
    removed = 0
    for line in (diff or "").splitlines():
        if line.startswith("+++") or line.startswith("---"):
            continue
        if line.startswith("+"):
            added += 1
        elif line.startswith("-"):
            removed += 1
    return added, removed


def _run(args: list[str], *, cwd: Path, timeout: int = 60) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        args,
        cwd=cwd,
        capture_output=True,
        text=True,
        timeout=timeout,
        shell=False,
    )


def _find_ruff(repo_root: Path) -> list[str] | None:
    if sys.platform == "win32":
        target_python = repo_root / ".venv" / "Scripts" / "python.exe"
    else:
        target_python = repo_root / ".venv" / "bin" / "python"
    if target_python.is_file():
        try:
            probe = subprocess.run(
                [str(target_python), "-c", "import ruff"],
                capture_output=True,
                timeout=10,
                shell=False,
            )
            if probe.returncode == 0:
                return [str(target_python), "-m", "ruff"]
        except Exception:
            pass
    ruff = shutil.which("ruff")
    return [ruff] if ruff else None


def validate_health_patch(
    *,
    file_path: str,
    original_content: str,
    unified_diff: str,
    repo_root: Path,
) -> HealthPatchValidation:
    errors: list[str] = []
    path = str(file_path or "").replace("\\", "/").lstrip("/")
    while path.startswith("./"):
        path = path[2:]
    if not path:
        errors.append("patch path is empty")
    if Path(path).is_absolute() or ".." in Path(path).parts:
        errors.append("patch path escapes the repository")
    denied = [
        item.strip()
        for item in settings.github_denied_paths.split(",")
        if item.strip()
    ]
    if any(path.startswith(item) for item in denied):
        errors.append(f"path is denied by policy: {path}")

    added, removed = _diff_counts(unified_diff)
    if added + removed == 0:
        errors.append("diff has no changed lines")
    if added + removed > settings.github_max_diff_lines:
        errors.append(
            f"diff exceeds {settings.github_max_diff_lines} changed lines "
            f"(got {added + removed})"
        )
    if diff_added_lines_contain_secret(unified_diff):
        errors.append("patch appears to contain a secret")

    if errors:
        return HealthPatchValidation(
            ok=False,
            errors=errors,
            added_lines=added,
            removed_lines=removed,
        )

    workdir = Path(tempfile.mkdtemp(prefix="opsflow-health-patch-"))
    try:
        target = workdir / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(original_content, encoding="utf-8")
        diff_file = workdir / "patch.diff"
        diff_file.write_text(
            unified_diff.rstrip("\n") + "\n",
            encoding="utf-8",
            newline="\n",
        )
        commands = [
            ["git", "init", "-q"],
            ["git", "config", "user.email", "opsflow@local"],
            ["git", "config", "user.name", "OpsFlow"],
            ["git", "add", "."],
            ["git", "commit", "-q", "-m", "base"],
            ["git", "apply", "--check", "patch.diff"],
            ["git", "apply", "patch.diff"],
        ]
        for command in commands:
            result = _run(command, cwd=workdir)
            if result.returncode != 0:
                errors.append(
                    f"{' '.join(command)} failed: "
                    f"{(result.stderr or result.stdout).strip()[:1000]}"
                )
                return HealthPatchValidation(
                    ok=False,
                    errors=errors,
                    added_lines=added,
                    removed_lines=removed,
                )
        compile_result = _run(
            [sys.executable, "-m", "py_compile", str(target)],
            cwd=workdir,
        )
        if compile_result.returncode != 0:
            errors.append(
                "patched file failed py_compile: "
                f"{(compile_result.stderr or compile_result.stdout).strip()[:1000]}"
            )
        ruff = _find_ruff(repo_root)
        if ruff:
            ruff_command = [*ruff, "check", str(target)]
            pyproject = repo_root / "pyproject.toml"
            if pyproject.is_file():
                ruff_command.extend(["--config", str(pyproject)])
            ruff_result = _run(ruff_command, cwd=repo_root)
            if ruff_result.returncode != 0:
                errors.append(
                    "patched file failed ruff: "
                    f"{(ruff_result.stdout or ruff_result.stderr).strip()[:1000]}"
                )
        return HealthPatchValidation(
            ok=not errors,
            errors=errors,
            added_lines=added,
            removed_lines=removed,
        )
    except Exception as exc:
        errors.append(f"validation crashed: {exc}")
        return HealthPatchValidation(
            ok=False,
            errors=errors,
            added_lines=added,
            removed_lines=removed,
        )
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


def _audit(
    session,
    finding: HealthFinding,
    action: str,
    details: dict[str, Any],
    *,
    actor: str = "agent",
) -> None:
    if session.get(Tenant, finding.tenant_id) is None:
        return
    payload = {
        "mapping_id": str(finding.mapping_id),
        "finding_id": str(finding.finding_id),
        "rule_id": finding.rule_id,
        "file_path": finding.file_path,
        "service": "",
        **details,
    }
    session.add(
        AuditLog(
            tenant_id=finding.tenant_id,
            action=action,
            actor=actor,
            details=payload,
        )
    )


def _default_client(mapping: RepositoryMapping) -> GitHubAppClient:
    return GitHubAppClient(
        app_id=settings.github_app_id,
        installation_id=(
            mapping.github_installation_id or settings.github_installation_id
        ),
        private_key_path=settings.github_app_private_key_path,
        repo=mapping.repo_full_name,
        api_url=settings.github_api_url,
    )


def _pr_body(
    finding: HealthFinding,
    mapping: RepositoryMapping,
    *,
    target_branch: str,
    base_sha: str,
    validation: HealthPatchValidation,
    test_result: ProjectTestResult,
    checks: dict[str, Any] | None = None,
) -> str:
    test_output = (test_result.output[-4_000:] if test_result.output else "")
    test_section = (
        f"- Command: `{test_result.command or 'not configured'}`\n"
        f"- Status: `{test_result.status}`\n"
        f"- Exit code: `{test_result.exit_code}`\n"
        f"- Duration: `{test_result.duration_ms} ms`\n"
    )
    if test_output:
        test_section += f"\n```text\n{test_output}\n```\n"
    ci_section = (
        f"```json\n{json.dumps(checks, indent=2)}\n```"
        if checks is not None
        else "Pending"
    )
    line = finding.line_start or "?"
    return f"""## OpsFlow AI Repository Health Draft Fix

**Finding:** `{finding.finding_id}`  
**Rule:** `{finding.rule_id}`  
**Category / severity:** `{finding.category}` / `{finding.severity}`  
**Agent:** `{finding.agent}` ({finding.source})  
**Project:** `{mapping.service}` (`{mapping.repo_full_name}`)  
**Target branch:** `{target_branch}`  
**Base commit:** `{base_sha}`  
**Location:** `{finding.file_path}:{line}`

### Evidence (redacted)

```text
{str((finding.evidence or {}).get("excerpt") or finding.evidence or "")[:1000]}
```

### Explanation

{finding.explanation}

### Suggested fix

{finding.suggested_fix or "See explanation."}

### Validation

- Added lines: {validation.added_lines}
- Removed lines: {validation.removed_lines}
- `git apply --check`: passed
- Python compile: passed
- Ruff / policy / secret scan: passed

### Tests

{test_section}

### CI

{ci_section}

### Review

AI-generated proactive change. Human review is required. Do not auto-merge.
"""


def _link_existing_pr(
    session,
    finding: HealthFinding,
    pr: Any,
    *,
    actor: str,
) -> dict:
    finding.status = "pr_opened"
    finding.branch_name = finding.branch_name or ""
    finding.pr_number = pr.number
    finding.pr_url = pr.url
    finding.pr_state = pr.state
    finding.fix_status = "pr_opened"
    finding.fix_error = None
    _audit(
        session,
        finding,
        "health.pr_exists",
        {"pr_number": pr.number, "pr_url": pr.url, "branch": finding.branch_name},
        actor=actor,
    )
    session.commit()
    return {
        "status": "pr_exists",
        "finding_id": str(finding.finding_id),
        "pr_number": pr.number,
        "pr_url": pr.url,
        "branch": finding.branch_name,
    }


def open_fix_pr(
    finding_id: uuid.UUID,
    tenant_id: str,
    *,
    actor: str = "agent",
    manual: bool = False,
    client_factory: Callable[[RepositoryMapping], Any] | None = None,
) -> dict:
    """Create (or link) a Draft PR for an auto-fixable finding."""
    if platform_kill_switch_active() or health_platform_kill_switch_active():
        log.bind(finding_id=str(finding_id)).info(
            "health fix skipped; platform kill switch is active"
        )
        return {
            "status": "platform_kill_switch",
            "finding_id": str(finding_id),
        }
    set_tenant_context(tenant_id)
    with SessionLocal() as session:
        finding = session.get(HealthFinding, finding_id)
        if finding is None or finding.tenant_id != tenant_id:
            return {"status": "finding_missing", "finding_id": str(finding_id)}
        mapping = session.get(RepositoryMapping, finding.mapping_id)
        if mapping is None:
            return {"status": "repo_mapping_missing", "finding_id": str(finding_id)}
        if finding.status in {"ignored", "resolved"}:
            return {
                "status": "finding_closed",
                "finding_id": str(finding_id),
                "finding_status": finding.status,
            }
        if finding.rule_id not in AUTO_FIX_RULES or not finding.auto_fixable:
            return {
                "status": "not_auto_fixable",
                "finding_id": str(finding_id),
                "rule_id": finding.rule_id,
            }
        if not effective_health_enabled(mapping):
            return {"status": "disabled", "finding_id": str(finding_id)}
        if is_analysis_only(mapping.tenant_id):
            return {"status": "analysis_only", "finding_id": str(finding_id)}
        if not manual and not health_auto_fix_enabled(mapping):
            return {"status": "auto_fix_disabled", "finding_id": str(finding_id)}

        target_branch = (mapping.target_branch or "").strip()
        if not target_branch:
            finding.fix_status = "target_branch_missing"
            finding.fix_error = "Project has no target branch"
            session.commit()
            return {"status": "target_branch_missing", "finding_id": str(finding_id)}

        repo_root = Path(mapping.local_repo_root).expanduser() if mapping.local_repo_root else None
        if repo_root is None or not repo_root.is_dir():
            finding.fix_status = "repo_root_missing"
            finding.fix_error = "Project has no valid local_repo_root"
            _audit(
                session,
                finding,
                "health.fix_skipped",
                {"reason": "repo_root_missing"},
                actor=actor,
            )
            session.commit()
            return {
                "status": "prerequisites_missing",
                "finding_id": str(finding_id),
                "reason": "repo_root_missing",
            }
        if not (mapping.test_command or "").strip():
            finding.fix_status = "test_command_missing"
            finding.fix_error = "Project has no test_command configured"
            _audit(
                session,
                finding,
                "health.fix_skipped",
                {"reason": "test_command_missing"},
                actor=actor,
            )
            session.commit()
            return {
                "status": "prerequisites_missing",
                "finding_id": str(finding_id),
                "reason": "test_command_missing",
            }

        branch_name = finding.branch_name or f"opsflow/health-{finding.fingerprint[:10]}"
        finding.branch_name = branch_name

        with span(
            "health.fix",
            kind="internal",
            attributes={
                "finding_id": str(finding.finding_id),
                "tenant_id": tenant_id,
                "finding.rule_id": finding.rule_id,
                "finding.file_path": finding.file_path,
                "health.manual": bool(manual),
            },
        ) as active:
            try:
                factory = client_factory or _default_client
                client = factory(mapping)
                base_sha = client.get_branch_sha(target_branch)

                find_pr = getattr(client, "find_open_pull_request", None)
                if callable(find_pr):
                    existing = find_pr(head_branch=branch_name, base_branch=target_branch)
                    if existing is not None:
                        return _link_existing_pr(
                            session, finding, existing, actor=actor
                        )

                with span(
                    "github.fetch_context",
                    kind="client",
                    attributes={"file_path": finding.file_path},
                ):
                    original_content, _blob_sha = client.get_file_at_sha(
                        finding.file_path, base_sha
                    )

                try:
                    patched_content = apply_deterministic_fix(
                        finding.rule_id,
                        original_content,
                        finding.evidence or {},
                    )
                except FixerError as exc:
                    finding.fix_status = "fix_failed"
                    finding.fix_error = str(exc)[:4000]
                    _audit(
                        session,
                        finding,
                        "health.fix_failed",
                        {"error": str(exc)[:2000]},
                        actor=actor,
                    )
                    session.commit()
                    return {
                        "status": "fix_failed",
                        "finding_id": str(finding_id),
                        "error": str(exc),
                    }

                unified_diff = "".join(
                    difflib.unified_diff(
                        original_content.splitlines(keepends=True),
                        patched_content.splitlines(keepends=True),
                        fromfile=f"a/{finding.file_path}",
                        tofile=f"b/{finding.file_path}",
                        n=3,
                    )
                )
                if not unified_diff.strip():
                    raise FixerError("generated fix produced no diff")

                with span(
                    "patch.validate",
                    kind="internal",
                    attributes={"file_path": finding.file_path},
                ) as validation_span:
                    validation = validate_health_patch(
                        file_path=finding.file_path,
                        original_content=original_content,
                        unified_diff=unified_diff,
                        repo_root=repo_root,
                    )
                    set_span_attributes(
                        validation_span,
                        {
                            "patch.valid": validation.ok,
                            "patch.added_lines": validation.added_lines,
                            "patch.removed_lines": validation.removed_lines,
                            "patch.error_count": len(validation.errors),
                        },
                    )
                if not validation.ok:
                    finding.fix_status = "patch_invalid"
                    finding.fix_error = "; ".join(validation.errors)[:4000]
                    _audit(
                        session,
                        finding,
                        "health.patch_invalid",
                        {
                            "errors": validation.errors,
                            "added_lines": validation.added_lines,
                            "removed_lines": validation.removed_lines,
                        },
                        actor=actor,
                    )
                    session.commit()
                    return {
                        "status": "patch_invalid",
                        "finding_id": str(finding_id),
                        "errors": validation.errors,
                    }

                with span(
                    "project.tests",
                    kind="internal",
                    attributes={
                        "file_path": finding.file_path,
                        "tests.command_configured": True,
                    },
                ) as tests_span:
                    test_result = run_project_tests(
                        repo_root=repo_root,
                        commit_sha=base_sha,
                        patch_diff=unified_diff,
                        test_command=mapping.test_command or "",
                    )
                    set_span_attributes(
                        tests_span,
                        {
                            "tests.status": test_result.status,
                            "tests.exit_code": test_result.exit_code,
                            "tests.duration_ms": test_result.duration_ms,
                        },
                    )
                if test_result.status != "passed":
                    finding.fix_status = "tests_failed"
                    finding.fix_error = (
                        test_result.error
                        or f"project tests did not pass (status={test_result.status}, "
                        f"exit={test_result.exit_code})"
                    )[:4000]
                    _audit(
                        session,
                        finding,
                        "health.tests_failed",
                        {
                            "status": test_result.status,
                            "command": test_result.command,
                            "exit_code": test_result.exit_code,
                            "output": test_result.output[-2_000:],
                        },
                        actor=actor,
                    )
                    session.commit()
                    return {
                        "status": "tests_failed",
                        "finding_id": str(finding_id),
                        "tests": test_result.as_dict(),
                    }

                base_commit = client.get_commit(base_sha)
                base_commit_sha = base_commit["sha"]
                base_tree_sha = base_commit["commit"]["tree"]["sha"]
                blob_sha = client.create_blob(patched_content)
                tree_sha = client.create_tree(
                    base_tree_sha,
                    finding.file_path,
                    blob_sha,
                )
                commit_message = (
                    f"fix(health): {finding.title}\n\n"
                    f"OpsFlow finding: {finding.finding_id}\n"
                    f"Rule: {finding.rule_id}"
                )
                fix_commit_sha = client.create_commit(
                    message=commit_message,
                    tree_sha=tree_sha,
                    parent_sha=base_commit_sha,
                )
                client.create_branch(branch=branch_name, sha=fix_commit_sha)
                with span(
                    "github.pr_open",
                    kind="client",
                    attributes={
                        "github.base_branch": target_branch,
                        "github.head_branch": branch_name,
                        "github.file_path": finding.file_path,
                    },
                ) as pr_span:
                    pr = client.open_draft_pr(
                        title=f"fix(health): {finding.title}",
                        body=_pr_body(
                            finding,
                            mapping,
                            target_branch=target_branch,
                            base_sha=base_commit_sha,
                            validation=validation,
                            test_result=test_result,
                            checks=None,
                        ),
                        head=branch_name,
                        base=target_branch,
                    )
                    set_span_attributes(pr_span, {"github.pr_number": pr.number})

                finding.status = "pr_opened"
                finding.pr_number = pr.number
                finding.pr_url = pr.url
                finding.pr_state = pr.state
                finding.fix_commit_sha = fix_commit_sha
                finding.ci_status = "pending"
                finding.fix_status = "pr_opened"
                finding.fix_error = None
                _audit(
                    session,
                    finding,
                    "health.pr_opened",
                    {
                        "branch": branch_name,
                        "pr_number": pr.number,
                        "pr_url": pr.url,
                        "commit_sha": fix_commit_sha,
                        "manual": bool(manual),
                    },
                    actor=actor,
                )
                session.commit()
                if settings.memory_enabled:
                    try:
                        schedule_health_finding_memory(
                            finding.tenant_id, finding.finding_id
                        )
                    except Exception:
                        log.bind(finding_id=str(finding.finding_id)).warning(
                            "failed to schedule health finding memory after PR open"
                        )
                if settings.health_notifications_enabled:
                    try:
                        from integrations.notifications import (
                            send_gmail_health_event,
                        )

                        send_gmail_health_event(
                            event="pr_created",
                            finding=finding,
                            service_name=mapping.service,
                        )
                    except Exception as exc:
                        log.bind(
                            finding_id=str(finding.finding_id),
                            error=str(exc),
                        ).warning("health PR notification failed")

                checks: dict[str, Any] = {"status": "pending", "required": []}
                required = required_checks()
                if required:
                    try:
                        with span(
                            "github.ci_wait",
                            kind="client",
                            attributes={
                                "github.pr_number": pr.number,
                                "github.commit_sha": fix_commit_sha,
                            },
                        ) as ci_span:
                            checks = client.wait_for_required_checks(
                                ref=fix_commit_sha,
                                required=required,
                                timeout_seconds=settings.health_ci_timeout_seconds,
                            )
                            set_span_attributes(
                                ci_span,
                                {
                                    "github.ci_status": checks.get("status", "pending"),
                                    "github.ci_failed": ",".join(
                                        checks.get("failed", [])
                                    ),
                                },
                            )
                    except Exception as exc:
                        log.bind(
                            finding_id=str(finding.finding_id),
                            error=str(exc),
                        ).warning("health PR CI wait failed; leaving pending")
                        checks = {
                            "status": "pending",
                            "required": list(required),
                            "error": str(exc)[:500],
                        }

                ci_status = str(checks.get("status") or "pending")
                finding.ci_status = ci_status
                if ci_status == "passed":
                    finding.fix_status = "ci_passed"
                elif ci_status == "failed":
                    finding.fix_status = "ci_failed"
                    update_state = getattr(client, "update_pr_state", None)
                    if callable(update_state):
                        try:
                            update_state(pr.number, state="closed")
                            finding.pr_state = "closed"
                            _audit(
                                session,
                                finding,
                                "health.pr_closed_ci_failed",
                                {
                                    "pr_number": pr.number,
                                    "failed_checks": checks.get("failed", []),
                                },
                                actor=actor,
                            )
                            if settings.health_notifications_enabled:
                                try:
                                    from integrations.notifications import (
                                        send_gmail_health_event,
                                    )

                                    send_gmail_health_event(
                                        event="ci_failed",
                                        finding=finding,
                                        service_name=mapping.service,
                                    )
                                except Exception as notify_exc:
                                    log.bind(
                                        finding_id=str(finding.finding_id),
                                        error=str(notify_exc),
                                    ).warning("health CI notification failed")
                        except Exception as exc:
                            log.bind(
                                finding_id=str(finding.finding_id),
                                error=str(exc),
                            ).warning("failed to close health PR after CI failure")
                else:
                    finding.fix_status = "pr_opened"

                try:
                    pr_state = client.get_pr(pr.number)
                    finding.pr_state = pr_state.get("state") or finding.pr_state
                    client.update_pr_body(
                        pr.number,
                        _pr_body(
                            finding,
                            mapping,
                            target_branch=target_branch,
                            base_sha=base_commit_sha,
                            validation=validation,
                            test_result=test_result,
                            checks=checks,
                        ),
                    )
                except Exception as exc:
                    log.bind(
                        finding_id=str(finding.finding_id),
                        error=str(exc),
                    ).warning("failed to refresh health PR body")

                _audit(
                    session,
                    finding,
                    f"health.ci_{ci_status}",
                    {
                        "pr_number": pr.number,
                        "required": list(checks.get("required", [])),
                        "failed": list(checks.get("failed", [])),
                    },
                    actor=actor,
                )
                session.commit()
                if settings.memory_enabled:
                    try:
                        schedule_health_finding_memory(
                            finding.tenant_id, finding.finding_id
                        )
                    except Exception:
                        log.bind(finding_id=str(finding.finding_id)).warning(
                            "failed to schedule health finding memory after CI update"
                        )
                set_span_attributes(
                    active,
                    {
                        "health.fix_status": finding.fix_status or "",
                        "github.pr_number": pr.number,
                        "github.ci_status": ci_status,
                    },
                )
                return {
                    "status": finding.fix_status,
                    "finding_id": str(finding.finding_id),
                    "pr_number": pr.number,
                    "pr_url": pr.url,
                    "branch": branch_name,
                    "commit_sha": fix_commit_sha,
                    "ci": checks,
                }
            except Exception as exc:
                finding.fix_status = "fix_failed"
                finding.fix_error = str(exc)[:4000]
                _audit(
                    session,
                    finding,
                    "health.fix_failed",
                    {"error": str(exc)[:2000]},
                    actor=actor,
                )
                session.commit()
                log.bind(
                    finding_id=str(finding.finding_id),
                    error=str(exc),
                ).exception("health fix failed")
                set_span_attributes(active, {"health.fix_status": "fix_failed"})
                return {
                    "status": "fix_failed",
                    "finding_id": str(finding_id),
                    "error": str(exc),
                }


__all__ = [
    "HealthPatchValidation",
    "open_fix_pr",
    "required_checks",
    "validate_health_patch",
]
