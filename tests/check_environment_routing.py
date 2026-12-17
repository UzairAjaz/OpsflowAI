from __future__ import annotations

import uuid
from datetime import datetime, timezone
from unittest.mock import patch

from app.routing.resolver import resolve_target_branch
from api.auth import Principal
from api.services.incidents import get_incident_detail
from db.models import Incident, ProjectEnvironmentRoute, RepositoryMapping
from db.session import SessionLocal
from ingestion.code_alert_schema import CodeAlertMessage
from ingestion.code_alerts import ingest_code_alert
from integrations.github_app import GitHubAppClient


def main() -> None:
    tenant_id = "retriva"
    service = f"routing-check-{uuid.uuid4().hex[:8]}"

    with SessionLocal() as session:
        try:
            mapping = RepositoryMapping(
                tenant_id=tenant_id,
                service=service,
                repo_full_name="UzairAjaz/Retriva-AI",
                target_branch="main",
                routing_fallback="project_branch",
            )
            session.add(mapping)
            session.flush()

            prod = ProjectEnvironmentRoute(
                mapping_id=mapping.mapping_id,
                tenant_id=tenant_id,
                source_log_group=f"/routing-check/{service}/prod",
                target_branch="main",
                environment="prod",
            )
            staging = ProjectEnvironmentRoute(
                mapping_id=mapping.mapping_id,
                tenant_id=tenant_id,
                source_log_group=f"/routing-check/{service}/staging",
                target_branch="staging",
                environment="staging",
            )
            qa = ProjectEnvironmentRoute(
                mapping_id=mapping.mapping_id,
                tenant_id=tenant_id,
                source_log_group=f"/routing-check/{service}/qa",
                target_branch="qa",
                environment="qa",
            )
            session.add_all([prod, staging, qa])
            session.flush()

            exact = resolve_target_branch(
                session,
                tenant_id,
                prod.source_log_group,
                "prod",
                mapping=mapping,
            )
            assert exact.routing_source == "exact_match"
            assert exact.target_branch == "main"
            assert exact.route_id == prod.route_id

            environment_match = resolve_target_branch(
                session,
                tenant_id,
                "/routing-check/unmapped",
                "qa",
                mapping=mapping,
            )
            assert environment_match.routing_source == "environment_match"
            assert environment_match.target_branch == "qa"

            session.add(
                ProjectEnvironmentRoute(
                    mapping_id=mapping.mapping_id,
                    tenant_id=tenant_id,
                    source_log_group=f"/routing-check/{service}/qa-2",
                    target_branch="qa-2",
                    environment="qa",
                )
            )
            session.flush()
            ambiguous = resolve_target_branch(
                session,
                tenant_id,
                "/routing-check/unmapped",
                "qa",
                mapping=mapping,
            )
            assert ambiguous.routing_source == "fallback"
            assert ambiguous.target_branch == "main"

            mapping.routing_fallback = "manual_review"
            manual = resolve_target_branch(
                session,
                tenant_id,
                "/routing-check/unmapped",
                "dev",
                mapping=mapping,
            )
            assert manual.routing_source == "unmapped"
            assert manual.analysis_only is True
            assert manual.status == "awaiting_routing"
            assert manual.target_branch is None

            mapping.routing_fallback = "analysis_only"
            analysis = resolve_target_branch(
                session,
                tenant_id,
                "/routing-check/unmapped",
                "dev",
                mapping=mapping,
            )
            assert analysis.routing_source == "unmapped"
            assert analysis.analysis_only is True
            assert analysis.status == "analysis_only"

            mapping.routing_fallback = "project_branch"
            session.flush()
            unmapped = resolve_target_branch(
                session,
                tenant_id,
                "/routing-check/unknown",
                "dev",
                mapping=None,
            )
            assert unmapped.routing_source == "unmapped"
            assert unmapped.analysis_only is True
            assert unmapped.mapping is None

            global_exact = resolve_target_branch(
                session,
                tenant_id,
                prod.source_log_group,
                None,
                mapping=None,
            )
            assert global_exact.routing_source == "exact_match"
            assert global_exact.mapping is not None
            assert global_exact.mapping.mapping_id == mapping.mapping_id

            alert = CodeAlertMessage(
                tenant_id=tenant_id,
                service=service,
                environment="prod",
                log_group=prod.source_log_group,
                log_stream="stream",
                commit_sha="a" * 40,
                error_class="TypeError",
                message="unhandled exception",
                file="app/example.py",
                line=6,
                timestamp=datetime.now(timezone.utc),
            )
            with patch.object(session, "commit", side_effect=session.flush):
                result = ingest_code_alert(session, alert)

            incident = session.get(Incident, result.incident_id)
            assert incident is not None
            assert incident.resolved_target_branch == "main"
            assert incident.route_id == prod.route_id
            assert incident.routing_source == "exact_match"
            assert incident.repository_mapping_id == mapping.mapping_id
            assert result.target_branch == "main"
            assert result.routing_source == "exact_match"

            detail = get_incident_detail(
                session,
                Principal(tenant_id=tenant_id, subject="routing-test", role="admin"),
                incident.thread_id,
            )
            assert detail.resolved_target_branch == "main"
            assert detail.routing_source == "exact_match"
            assert detail.routing_route is not None
            assert detail.routing_route.source_log_group == prod.source_log_group
            assert detail.project is not None
            assert detail.project.routing_fallback == "project_branch"

            client = object.__new__(GitHubAppClient)
            with patch.object(
                client,
                "_request",
                return_value={
                    "number": 99,
                    "html_url": "https://github.com/example/pull/99",
                    "state": "open",
                    "draft": True,
                    "head": {"sha": "abc123"},
                    "base": {"ref": "staging"},
                },
            ) as request:
                pull = client.open_draft_pr(
                    title="test",
                    body="test",
                    head="opsflow/test",
                    base="staging",
                )
            payload = request.call_args.kwargs["json"]
            assert payload["base"] == "staging"
            assert pull.base_branch == "staging"
        finally:
            session.rollback()

    print("[ok] environment routing resolver and ingestion snapshot checks passed")


if __name__ == "__main__":
    main()
