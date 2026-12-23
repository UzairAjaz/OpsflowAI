from __future__ import annotations

import uuid
from dataclasses import dataclass

from app.agents.runtime.memory import schedule_incident_memory
from app.config import settings
from app.revert.patch import (
    RevertConflictError,
    build_unified_diff,
    reverse_apply_unified_diff,
)
from db.models import AuditLog, Incident, RepositoryMapping, Tenant
from db.session import SessionLocal
from integrations.github_app import GitHubAppClient
from observability.logging import get_logger
from observability.tracing import set_span_attributes, span

log = get_logger(stage="revert")


@dataclass(frozen=True)
class _RevertContext:
    incident_id: uuid.UUID
    thread_id: str
    tenant_id: str
    service: str
    file_path: str
    error_class: str | None
    line_number: int | None
    pr_url: str | None
    model_name: str | None
    repo_full_name: str
    github_installation_id: int | None
    target_branch: str
    base_branch: str
    previous_status: str | None
    fix_commit_sha: str | None
    base_commit_sha: str | None
    patch_diff: str | None
    reason: str


def _mapping(session, incident: Incident) -> RepositoryMapping | None:
    if not incident.repository_mapping_id:
        return None
    return session.get(RepositoryMapping, incident.repository_mapping_id)


def _body(context: _RevertContext) -> str:
    original = context.pr_url or "(unknown)"
    fix_commit = context.fix_commit_sha or "(stored patch diff)"
    return f"""## OpsFlow AI Draft Revert

This Draft PR reverts only the specific fix for incident `{context.thread_id}`.

- **Reason:** {context.reason}
- **Service:** `{context.service}`
- **Original fix PR:** {original}
- **Fix commit/diff:** `{fix_commit}`
- **Original error:** `{context.error_class or 'unknown'}` at `{context.file_path}:{context.line_number}`
- **AI model:** `{context.model_name or settings.ollama_code_model}`
- **Cost:** `$0.00`

The revert applies the inverse of the fix diff only. Subsequent legitimate
changes to `{context.file_path}` are preserved.

**Human review is required. This Draft PR must not be auto-merged.**
"""


def _resolve_reverted_content(
    client: GitHubAppClient,
    context: _RevertContext,
    current_content: str,
) -> str:
    """Return the current file with only the fix commit/diff reversed."""
    patch_error: Exception | None = None
    if context.patch_diff and context.patch_diff.strip():
        try:
            return reverse_apply_unified_diff(current_content, context.patch_diff)
        except RevertConflictError as exc:
            patch_error = exc

    if context.fix_commit_sha:
        fix_commit = client.get_commit(context.fix_commit_sha)
        parents = fix_commit.get("parents") or []
        parent_sha = None
        if parents and isinstance(parents[0], dict):
            parent_sha = parents[0].get("sha")
        parent_sha = parent_sha or context.base_commit_sha
        if not parent_sha:
            raise RevertConflictError(
                "fix commit parent could not be resolved for a surgical revert"
            )
        before_content, _ = client.get_file_at_sha(context.file_path, parent_sha)
        after_content, _ = client.get_file_at_sha(
            context.file_path,
            context.fix_commit_sha,
        )
        if before_content == after_content:
            raise RevertConflictError("fix commit did not change the incident file")
        diff_text = build_unified_diff(
            before_content,
            after_content,
            context.file_path,
        )
        return reverse_apply_unified_diff(current_content, diff_text)

    if patch_error is not None:
        raise patch_error
    raise RevertConflictError(
        "incident has no fix commit or stored patch diff to revert"
    )


def _perform_revert(context: _RevertContext) -> dict:
    client = GitHubAppClient(
        app_id=settings.github_app_id,
        installation_id=(
            context.github_installation_id or settings.github_installation_id
        ),
        private_key_path=settings.github_app_private_key_path,
        repo=context.repo_full_name,
        api_url=settings.github_api_url,
    )

    base_sha = client.get_branch_sha(context.base_branch)
    base_commit = client.get_commit(base_sha)
    base_tree_sha = base_commit["commit"]["tree"]["sha"]
    current_content, _ = client.get_file_at_sha(context.file_path, base_sha)
    reverted_content = _resolve_reverted_content(client, context, current_content)
    if reverted_content == current_content:
        raise RevertConflictError("surgical revert produced no file changes")

    blob_sha = client.create_blob(reverted_content)
    tree_sha = client.create_tree(
        base_tree_sha,
        context.file_path,
        blob_sha,
    )
    revert_branch = f"opsflow/revert-{context.thread_id.replace('inc-', '')}"
    commit_sha = client.create_commit(
        message=(
            f"revert: undo OpsFlow fix for {context.thread_id}\n\n"
            f"Reason: {context.reason}"
        ),
        tree_sha=tree_sha,
        parent_sha=base_sha,
    )
    client.create_branch(branch=revert_branch, sha=commit_sha)
    pr = client.open_draft_pr(
        title=f"revert: OpsFlow fix for {context.thread_id}",
        body=_body(context),
        head=revert_branch,
        base=context.base_branch,
    )
    return {
        "revert_pr_number": pr.number,
        "revert_pr_url": pr.url,
        "revert_branch": revert_branch,
        "target_branch": context.base_branch,
    }


def _record_revert_failure(
    incident_id: uuid.UUID,
    *,
    reason: str,
    error: str,
) -> None:
    try:
        with SessionLocal() as session:
            incident = session.get(Incident, incident_id)
            if incident is None:
                return
            # Keep status='reverting' so the failed attempt is visible and the
            # incident is not silently treated as resolved/terminal.
            incident.status = "reverting"
            incident.revert_status = "failed"
            if session.get(Tenant, incident.tenant_id) is not None:
                session.add(
                    AuditLog(
                        tenant_id=incident.tenant_id,
                        incident_id=incident.incident_id,
                        action="revert.failed",
                        actor="agent",
                        details={
                            "reason": reason[:1000],
                            "error": error[:2000],
                        },
                    )
                )
            session.commit()
            try:
                schedule_incident_memory(
                    incident.incident_id,
                    incident.tenant_id,
                    include_verification=True,
                    include_revert=True,
                )
            except Exception:
                log.bind(incident_id=str(incident_id)).warning(
                    "failed to schedule memory ingestion after revert failure"
                )
    except Exception:
        log.bind(incident_id=str(incident_id)).exception(
            "failed to persist revert failure state"
        )


def create_revert_pr(incident_id: uuid.UUID, *, reason: str) -> dict:
    """Create a Draft PR that surgically reverts the incident's fix commit/diff.

    The incident is committed as ``status='reverting'`` before any GitHub/git
    revert operation is attempted. Failures are recorded on the incident and
    returned as a result instead of raising into the worker loop.
    """
    with SessionLocal() as session:
        incident = session.get(Incident, incident_id)
        if incident is None:
            return {"status": "incident_missing"}
        if incident.revert_pr_url:
            return {
                "status": "exists",
                "revert_pr_number": incident.revert_pr_number,
                "revert_pr_url": incident.revert_pr_url,
            }
        mapping = _mapping(session, incident)
        if mapping is None:
            return {"status": "repo_mapping_missing"}
        if not incident.file_path or not (
            incident.fix_commit_sha or incident.patch_diff
        ):
            return {"status": "missing_context"}

        merged = bool(incident.merged_at or incident.merge_commit_sha)
        target_branch = (
            incident.resolved_target_branch or mapping.target_branch or ""
        ).strip()
        base_branch = (
            target_branch
            if merged
            else (incident.branch_name or target_branch or "").strip()
        )
        if not base_branch:
            return {"status": "missing_context"}

        previous_status = incident.status
        incident.status = "reverting"
        incident.revert_status = "reverting"
        session.commit()

        context = _RevertContext(
            incident_id=incident.incident_id,
            thread_id=incident.thread_id,
            tenant_id=incident.tenant_id,
            service=incident.service,
            file_path=incident.file_path,
            error_class=incident.error_class,
            line_number=incident.line_number,
            pr_url=incident.pr_url,
            model_name=incident.model_name,
            repo_full_name=mapping.repo_full_name,
            github_installation_id=mapping.github_installation_id,
            target_branch=target_branch,
            base_branch=base_branch,
            previous_status=previous_status,
            fix_commit_sha=incident.fix_commit_sha,
            base_commit_sha=incident.commit_sha,
            patch_diff=incident.patch_diff,
            reason=reason,
        )

    try:
        with span(
            "revert.create_pr",
            kind="internal",
            attributes={
                "incident_id": str(context.incident_id),
                "revert.file_path": context.file_path,
                "revert.base_branch": context.base_branch,
            },
        ) as active:
            created = _perform_revert(context)
            set_span_attributes(
                active,
                {
                    "revert.status": "created",
                    "revert.pr_number": created.get("revert_pr_number"),
                },
            )
    except Exception as exc:
        error_text = str(exc)[:1000]
        log.bind(
            incident_id=str(context.incident_id),
            reason=reason,
            error=error_text,
        ).exception("surgical revert failed")
        _record_revert_failure(
            context.incident_id,
            reason=reason,
            error=error_text,
        )
        return {
            "status": "revert_failed",
            "incident_id": str(context.incident_id),
            "error": error_text,
        }

    restore_status = (
        context.previous_status
        if context.previous_status and context.previous_status != "reverting"
        else "resurfaced"
    )
    with SessionLocal() as session:
        incident = session.get(Incident, context.incident_id)
        if incident is None:
            return {"status": "incident_missing"}
        incident.revert_pr_number = created["revert_pr_number"]
        incident.revert_pr_url = created["revert_pr_url"]
        incident.revert_status = "draft"
        if incident.status == "reverting":
            incident.status = restore_status
        if session.get(Tenant, incident.tenant_id) is not None:
            session.add(
                AuditLog(
                    tenant_id=incident.tenant_id,
                    incident_id=incident.incident_id,
                    action="revert.pr_opened",
                    actor="agent",
                    details={
                        "revert_pr_number": created["revert_pr_number"],
                        "revert_pr_url": created["revert_pr_url"],
                        "reason": reason,
                        "fix_commit_sha": context.fix_commit_sha or "",
                        "base_branch": context.base_branch,
                    },
                )
            )
        session.commit()
        try:
            schedule_incident_memory(
                incident.incident_id,
                incident.tenant_id,
                include_verification=True,
                include_revert=True,
            )
        except Exception:
            log.bind(incident_id=str(incident.incident_id)).warning(
                "failed to schedule memory ingestion after revert creation"
            )

    log.bind(
        incident_id=str(context.incident_id),
        revert_pr=created["revert_pr_number"],
        reason=reason,
    ).info("Draft revert PR created")
    return {
        "status": "created",
        **created,
    }
