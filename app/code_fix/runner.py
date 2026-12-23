from __future__ import annotations

import argparse
import json
import uuid
from pathlib import Path

from app.agents.runtime.memory import (
    retrieve_context_for_incident,
    schedule_incident_memory,
)
from app.code_fix.context import fetch_code_context
from app.code_fix.kill_switch import (
    effective_code_fix_enabled,
    is_analysis_only,
    platform_kill_switch_active,
)
from app.code_fix.llm import generate_patch
from app.code_fix.test_runner import ProjectTestResult, run_project_tests
from app.code_fix.validation import validate_patch
from app.config import settings
from app.llm_guardrails import LLMGuardrailError
from db.models import AuditLog, Incident, RepositoryMapping, Tenant
from db.session import SessionLocal
from db.tenant_context import set_tenant_context
from integrations.github_app import GitHubAppClient
from integrations.notifications import send_gmail_event
from observability.logging import get_logger
from observability.tracing import set_span_attributes, span
from worker.incident_lock import (
    claim_incident,
    incident_exists,
    release_incident,
)

log = get_logger(stage="code_fix.runner")


def _mapping_for(session, incident: Incident) -> RepositoryMapping | None:
    if incident.repository_mapping_id:
        mapping = session.get(RepositoryMapping, incident.repository_mapping_id)
        if mapping is not None:
            return mapping
    return None


def _pr_body(
    incident: Incident,
    patch,
    validation,
    check_summary,
    test_result: ProjectTestResult | None = None,
) -> str:
    test_command = test_result.command if test_result and test_result.command else "not configured"
    test_status = test_result.status if test_result else "not configured"
    test_exit = test_result.exit_code if test_result else None
    test_duration = test_result.duration_ms if test_result else 0
    test_output = (
        test_result.output[-4_000:] if test_result and test_result.output else ""
    )
    test_section = (
        f"- Command: `{test_command}`\n"
        f"- Status: `{test_status}`\n"
        f"- Exit code: `{test_exit}`\n"
        f"- Duration: `{test_duration} ms`\n"
    )
    if test_output:
        test_section += f"\n```text\n{test_output}\n```\n"
    return f"""## OpsFlow AI Draft Fix

**Incident:** `{incident.thread_id}`  
**Service:** `{incident.service}`  
**Environment:** `{incident.environment or 'unknown'}`  
**Commit:** `{incident.commit_sha or 'unknown'}`  
**Target branch:** `{incident.resolved_target_branch or 'unknown'}`<br />
**Error:** `{incident.error_class or 'unknown'}` at `{incident.file_path}:{incident.line_number}`

### Explanation

{patch.explanation}

### Validation

- Added lines: {validation.added_lines}
- Removed lines: {validation.removed_lines}
- `git apply --check`: passed
- Python compile: passed
- Ruff: passed
- Secret scan: passed

### Tests

{test_section}

### CI

```text
{json.dumps(check_summary, indent=2)}
```

### Review

AI-generated change. Human review is required. Do not auto-merge.
"""


def _audit(session, incident: Incident, action: str, details: dict) -> None:
    if session.get(Tenant, incident.tenant_id) is None:
        return
    session.add(
        AuditLog(
            tenant_id=incident.tenant_id,
            incident_id=incident.incident_id,
            action=action,
            actor="agent",
            details=details,
        )
    )


def run_code_fix(
    incident_id: uuid.UUID,
    *,
    force: bool = False,
    tenant_id: str | None = None,
) -> dict:
    if platform_kill_switch_active():
        log.bind(incident_id=str(incident_id)).info(
            "code fix skipped; platform kill switch is active"
        )
        return {
            "status": "platform_kill_switch",
            "incident_id": str(incident_id),
        }
    if not claim_incident(incident_id):
        if not incident_exists(incident_id):
            raise SystemExit(f"Incident not found: {incident_id}")
        log.bind(incident_id=str(incident_id)).info(
            "code fix skipped; incident is locked by another worker"
        )
        return {
            "status": "already_processing",
            "incident_id": str(incident_id),
        }
    try:
        with span(
            "code_fix.run",
            kind="internal",
            attributes={
                "incident_id": str(incident_id),
                "tenant_id": tenant_id or "",
                "code_fix.force": bool(force),
            },
        ) as active:
            result = _run_code_fix_locked(
                incident_id,
                force=force,
                tenant_id=tenant_id,
            )
            set_span_attributes(
                active,
                {"code_fix.status": str(result.get("status", ""))},
            )
            try:
                schedule_incident_memory(incident_id, tenant_id)
            except Exception:
                log.bind(incident_id=str(incident_id)).warning(
                    "failed to schedule memory ingestion after code fix"
                )
            return result
    finally:
        release_incident(incident_id)


def _run_code_fix_locked(
    incident_id: uuid.UUID,
    *,
    force: bool = False,
    tenant_id: str | None = None,
) -> dict:
    set_tenant_context(tenant_id)
    with SessionLocal() as session:
        incident = session.get(Incident, incident_id)
        if incident is None:
            raise SystemExit(f"Incident not found: {incident_id}")

        mapping = _mapping_for(session, incident)
        if mapping is None:
            incident.fix_status = "repo_mapping_missing"
            incident.fix_error = "No repository mapping for incident"
            session.commit()
            return {"status": "repo_mapping_missing", "incident_id": str(incident_id)}

        target_branch = (
            incident.resolved_target_branch or mapping.target_branch or ""
        ).strip()
        if (
            incident.routing_source == "unmapped"
            or incident.status == "awaiting_routing"
        ):
            incident.fix_status = "routing_unresolved"
            incident.fix_error = (
                "No environment route resolved a target branch for this incident"
            )
            session.commit()
            return {"status": "routing_unresolved", "incident_id": str(incident_id)}

        if target_branch and not incident.resolved_target_branch:
            incident.resolved_target_branch = target_branch

        if not target_branch:
            incident.fix_status = "target_branch_missing"
            incident.fix_error = "Incident has no resolved target branch"
            session.commit()
            return {"status": "target_branch_missing", "incident_id": str(incident_id)}

        if not force and (
            not effective_code_fix_enabled(mapping)
            or is_analysis_only(incident.tenant_id)
            or incident.analysis_only
        ):
            incident.fix_status = "disabled"
            incident.fix_error = "Code fix is disabled or incident is analysis-only"
            session.commit()
            return {"status": "disabled", "incident_id": str(incident_id)}

        if not mapping.local_repo_root:
            incident.fix_status = "repo_root_missing"
            incident.fix_error = "Repository mapping has no local_repo_root"
            session.commit()
            return {"status": "repo_root_missing", "incident_id": str(incident_id)}

        if not incident.commit_sha:
            incident.fix_status = "commit_sha_missing"
            incident.fix_error = "Incident has no commit_sha"
            session.commit()
            return {"status": "commit_sha_missing", "incident_id": str(incident_id)}

        if not force and incident.status in {"resolved", "resurfaced", "rejected"}:
            log.bind(
                incident_id=str(incident_id),
                status=incident.status,
            ).info("code fix skipped; incident is terminal")
            return {
                "status": "incident_terminal",
                "incident_id": str(incident_id),
                "incident_status": incident.status,
            }

        if not force and incident.pr_number is not None:
            log.bind(
                incident_id=str(incident_id),
                pr_number=incident.pr_number,
            ).info("code fix skipped; a pull request already exists")
            return {
                "status": "pr_exists",
                "incident_id": str(incident_id),
                "pr_number": incident.pr_number,
                "pr_url": incident.pr_url,
            }

        incident.fix_status = "generating"
        incident.fix_error = None
        session.commit()

        try:
            client = GitHubAppClient(
                app_id=settings.github_app_id,
                installation_id=(
                    mapping.github_installation_id
                    or settings.github_installation_id
                ),
                private_key_path=settings.github_app_private_key_path,
                repo=mapping.repo_full_name,
                api_url=settings.github_api_url,
            )
            with span(
                "github.fetch_context",
                kind="client",
                attributes={
                    "file_path": incident.file_path or "",
                    "commit_sha": incident.commit_sha or "",
                },
            ) as fetch_span:
                context = fetch_code_context(
                    client,
                    commit_sha=incident.commit_sha,
                    file_path=incident.file_path or "",
                    line=incident.line_number or 0,
                )
                set_span_attributes(
                    fetch_span,
                    {"context.end_line": context.end_line},
                )
            memory_context = ""
            try:
                memory_memories, memory_context, memory_injected = (
                    retrieve_context_for_incident(session, incident, mapping)
                )
                log.bind(
                    incident_id=str(incident_id),
                    memories=len(memory_memories),
                    injected=memory_injected,
                ).info("incident memory retrieved")
            except Exception:
                memory_context = ""
                log.bind(incident_id=str(incident_id)).warning(
                    "memory retrieval failed; generating patch without memory"
                )
            patch = generate_patch(
                context,
                {
                    "error_class": incident.error_class,
                    "message": incident.error_message or "",
                    "environment": incident.environment,
                    "commit_sha": incident.commit_sha,
                    "stack_trace": incident.stack_trace or "",
                },
                memory_context=memory_context,
            )
            incident.patch_diff = patch.unified_diff
            incident.model_name = settings.ollama_code_model
            incident.fix_status = "patch_generated"
            session.commit()

            with span(
                "patch.validate",
                kind="internal",
                attributes={"file_path": context.file_path},
            ) as validation_span:
                validation = validate_patch(
                    context,
                    patch,
                    repo_root=Path(mapping.local_repo_root),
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
            validation_payload = {
                "static": {
                    "ok": validation.ok,
                    "errors": validation.errors,
                    "added_lines": validation.added_lines,
                    "removed_lines": validation.removed_lines,
                },
                "tests": {"status": "not_run"},
            }
            if not validation.ok:
                incident.validation_result = validation_payload
                incident.fix_status = "patch_invalid"
                incident.fix_error = "; ".join(validation.errors)
                _audit(
                    session,
                    incident,
                    "code_fix.patch_invalid",
                    {"errors": validation.errors},
                )
                session.commit()
                return {
                    "status": "patch_invalid",
                    "incident_id": str(incident_id),
                    "errors": validation.errors,
                }

            with span(
                "project.tests",
                kind="internal",
                attributes={
                    "file_path": context.file_path,
                    "tests.command_configured": bool(mapping.test_command),
                },
            ) as tests_span:
                test_result = run_project_tests(
                    repo_root=Path(mapping.local_repo_root),
                    commit_sha=incident.commit_sha,
                    patch_diff=patch.unified_diff,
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
            validation_payload["tests"] = test_result.as_dict()
            incident.validation_result = validation_payload
            if test_result.status in {"failed", "timeout", "error"}:
                incident.fix_status = "tests_failed"
                incident.fix_error = (
                    test_result.error
                    or f"project test command failed (exit {test_result.exit_code})"
                )
                _audit(
                    session,
                    incident,
                    "code_fix.tests_failed",
                    {
                        "status": test_result.status,
                        "command": test_result.command,
                        "exit_code": test_result.exit_code,
                        "output": test_result.output[-2_000:],
                    },
                )
                session.commit()
                return {
                    "status": "tests_failed",
                    "incident_id": str(incident_id),
                    "tests": test_result.as_dict(),
                }

            base_commit = client.get_commit(incident.commit_sha)
            base_sha = base_commit["sha"]
            base_tree_sha = base_commit["commit"]["tree"]["sha"]
            blob_sha = client.create_blob(validation.patched_content)
            tree_sha = client.create_tree(
                base_tree_sha,
                context.file_path,
                blob_sha,
            )
            branch = f"opsflow/fix-{incident.thread_id.replace('inc-', '')}"
            commit_message = (
                f"fix: resolve {incident.error_class or 'error'} in "
                f"{context.file_path}\n\n"
                f"OpsFlow incident: {incident.thread_id}"
            )
            fix_commit_sha = client.create_commit(
                message=commit_message,
                tree_sha=tree_sha,
                parent_sha=base_sha,
            )
            client.create_branch(branch=branch, sha=fix_commit_sha)
            with span(
                "github.pr_open",
                kind="client",
                attributes={
                    "github.base_branch": target_branch,
                    "github.head_branch": branch,
                    "github.file_path": context.file_path,
                },
            ) as pr_span:
                pr = client.open_draft_pr(
                    title=f"fix: {incident.error_class or 'error'} in {context.file_path}",
                    body=_pr_body(
                        incident,
                        patch,
                        validation,
                        {"status": "pending"},
                        test_result,
                    ),
                    head=branch,
                    base=target_branch,
                )
                set_span_attributes(
                    pr_span,
                    {"github.pr_number": pr.number},
                )
            incident.branch_name = branch
            incident.pr_number = pr.number
            incident.pr_url = pr.url
            incident.pr_state = pr.state
            incident.fix_status = "pr_opened"
            incident.ci_status = "pending"
            incident.fix_commit_sha = fix_commit_sha
            _audit(
                session,
                incident,
                "code_fix.pr_opened",
                {
                    "branch": branch,
                    "pr_number": pr.number,
                    "pr_url": pr.url,
                    "commit_sha": fix_commit_sha,
                },
            )
            session.commit()
            send_gmail_event(
                event="pr_created",
                incident=incident,
                pr_url=pr.url,
            )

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
                    required=("test", "lint"),
                    timeout_seconds=300,
                )
                set_span_attributes(
                    ci_span,
                    {
                        "github.ci_status": checks["status"],
                        "github.ci_failed": ",".join(checks.get("failed", [])),
                    },
                )
            incident.ci_status = checks["status"]
            incident.fix_status = f"ci_{checks['status']}"
            if checks["status"] == "passed":
                incident.status = "awaiting_review"
            elif checks["status"] == "failed":
                incident.status = "ci_failed"
            # Persist the CI outcome before any revert attempt. create_revert_pr
            # uses its own session and commits status='reverting' itself, so the
            # state must be visible before we call it and must not be refreshed
            # away afterwards.
            session.commit()
            if checks["status"] == "failed":
                from app.revert.service import create_revert_pr

                try:
                    revert = create_revert_pr(
                        incident.incident_id,
                        reason="GitHub Actions CI failed on the fix PR",
                    )
                except Exception as exc:
                    revert = {"status": "revert_failed", "error": str(exc)[:1000]}
                    log.bind(
                        incident_id=str(incident.incident_id),
                        error=str(exc),
                    ).exception("CI failure revert raised unexpectedly")
                session.expire_all()
                refreshed = session.get(
                    Incident,
                    incident.incident_id,
                    populate_existing=True,
                )
                if refreshed is not None:
                    incident = refreshed
                send_gmail_event(
                    event="resurfaced",
                    incident=incident,
                    pr_url=incident.pr_url,
                    revert_pr_url=incident.revert_pr_url,
                )
                log.bind(
                    incident_id=str(incident.incident_id),
                    revert=revert,
                ).info("CI failure revert flow completed")
            pr_state = client.get_pr(pr.number)
            incident.pr_state = pr_state.get("state")
            client.update_pr_body(
                pr.number,
                _pr_body(incident, patch, validation, checks, test_result),
            )
            _audit(
                session,
                incident,
                f"code_fix.ci_{checks['status']}",
                checks,
            )
            session.commit()
            return {
                "status": incident.fix_status,
                "incident_id": str(incident_id),
                "pr_number": pr.number,
                "pr_url": pr.url,
                "branch": branch,
                "commit_sha": fix_commit_sha,
                "ci": checks,
            }
        except LLMGuardrailError as exc:
            incident.fix_status = "fix_failed"
            incident.fix_error = str(exc)[:4000]
            failures = [
                {
                    "attempt": failure.attempt,
                    "category": failure.category,
                    "message": failure.message[:500],
                    "validation_errors": list(failure.validation_errors)[:10],
                }
                for failure in exc.failures
            ]
            _audit(
                session,
                incident,
                "code_fix.llm_failed",
                {
                    "error": str(exc)[:2000],
                    "attempts": exc.attempts,
                    "failures": failures,
                },
            )
            session.commit()
            log.bind(
                incident_id=str(incident_id),
                error=str(exc),
                attempts=exc.attempts,
            ).exception("code fix LLM guardrail failed")
            return {
                "status": "fix_failed",
                "incident_id": str(incident_id),
                "error": str(exc),
                "attempts": exc.attempts,
            }
        except Exception as exc:
            incident.fix_status = "fix_failed"
            incident.fix_error = str(exc)[:4000]
            _audit(session, incident, "code_fix.failed", {"error": str(exc)[:2000]})
            session.commit()
            log.bind(incident_id=str(incident_id), error=str(exc)).exception(
                "code fix failed"
            )
            return {
                "status": "fix_failed",
                "incident_id": str(incident_id),
                "error": str(exc),
            }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run a local OpsFlow code fix")
    parser.add_argument("incident_id", help="Incident UUID")
    parser.add_argument(
        "--force",
        action="store_true",
        help="Run even if the incident was marked analysis-only",
    )
    args = parser.parse_args()
    result = run_code_fix(uuid.UUID(args.incident_id), force=args.force)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
