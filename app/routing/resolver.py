from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from db.models import ProjectEnvironmentRoute, RepositoryMapping


@dataclass(frozen=True)
class RoutingDecision:
    """Result of resolving a CloudWatch log group to a Git target branch.

    ``target_branch``, ``route_id`` and ``routing_source`` are the values
    snapshotted on the incident. The remaining fields tell the ingestion path
    how to treat the incident and which project the route belongs to.
    """

    target_branch: str | None
    route_id: UUID | None
    routing_source: str
    analysis_only: bool = False
    status: str | None = None
    mapping: RepositoryMapping | None = None


def _route_query(
    tenant_id: str,
    *,
    mapping: RepositoryMapping | None,
):
    statement = (
        select(ProjectEnvironmentRoute)
        .join(
            RepositoryMapping,
            RepositoryMapping.mapping_id == ProjectEnvironmentRoute.mapping_id,
        )
        .where(
            ProjectEnvironmentRoute.tenant_id == tenant_id,
            ProjectEnvironmentRoute.enabled.is_(True),
            RepositoryMapping.enabled.is_(True),
        )
    )
    if mapping is not None:
        statement = statement.where(
            ProjectEnvironmentRoute.mapping_id == mapping.mapping_id
        )
    return statement


def resolve_target_branch(
    session: Session,
    tenant_id: str,
    log_group: str | None,
    environment: str | None,
    *,
    mapping: RepositoryMapping | None = None,
) -> RoutingDecision:
    """Resolve a log group/environment to a target branch.

    Resolution order:
    1. Exact route on ``(tenant_id, source_log_group)``.
    2. Environment match, only when it is unambiguous.
    3. The project's fallback policy.
    4. Unmapped.

    ``mapping`` is optional for callers that already resolved a project by
    service. When omitted, an exact route can still identify its project.
    Pass a mapping whenever the fallback policy must be evaluated.
    """

    tenant = (tenant_id or "").strip()
    source = (log_group or "").strip()
    environment_value = (environment or "").strip()

    if source:
        routes = (
            session.execute(
                _route_query(tenant, mapping=mapping).where(
                    ProjectEnvironmentRoute.source_log_group == source
                )
            )
            .scalars()
            .all()
        )
        if len(routes) == 1:
            route = routes[0]
            resolved_mapping = mapping or route.mapping
            return RoutingDecision(
                target_branch=route.target_branch,
                route_id=route.route_id,
                routing_source="exact_match",
                mapping=resolved_mapping,
            )
        if len(routes) > 1:
            # More than one project claims this log group. Do not guess a
            # branch; send the incident to manual routing instead.
            return RoutingDecision(
                target_branch=None,
                route_id=None,
                routing_source="unmapped",
                analysis_only=True,
                status="awaiting_routing",
                mapping=mapping,
            )

    if environment_value:
        routes = (
            session.execute(
                _route_query(tenant, mapping=mapping).where(
                    func.lower(ProjectEnvironmentRoute.environment)
                    == environment_value.lower()
                )
            )
            .scalars()
            .all()
        )
        if len(routes) == 1:
            route = routes[0]
            resolved_mapping = mapping or route.mapping
            return RoutingDecision(
                target_branch=route.target_branch,
                route_id=route.route_id,
                routing_source="environment_match",
                mapping=resolved_mapping,
            )
        # Multiple routes share this environment. Treat it as ambiguous and
        # fall through to the project policy rather than selecting arbitrarily.

    if mapping is None:
        return RoutingDecision(
            target_branch=None,
            route_id=None,
            routing_source="unmapped",
            analysis_only=True,
            status="analysis_only",
            mapping=None,
        )

    fallback = (mapping.routing_fallback or "project_branch").strip()
    if fallback == "project_branch":
        branch = (mapping.target_branch or "main").strip()
        return RoutingDecision(
            target_branch=branch,
            route_id=None,
            routing_source="fallback",
            mapping=mapping,
        )

    if fallback == "manual_review":
        return RoutingDecision(
            target_branch=None,
            route_id=None,
            routing_source="unmapped",
            analysis_only=True,
            status="awaiting_routing",
            mapping=mapping,
        )

    if fallback == "analysis_only":
        return RoutingDecision(
            target_branch=None,
            route_id=None,
            routing_source="unmapped",
            analysis_only=True,
            status="analysis_only",
            mapping=mapping,
        )

    # The database check constraint should prevent this. Fail closed.
    return RoutingDecision(
        target_branch=None,
        route_id=None,
        routing_source="unmapped",
        analysis_only=True,
        status="awaiting_routing",
        mapping=mapping,
    )


__all__ = ["RoutingDecision", "resolve_target_branch"]
