from __future__ import annotations

from typing import Iterable

from observability.logging import get_logger
from observability.tracing import set_span_attributes, span

from app.agents.runtime.contracts import (
    AgentContext,
    AgentResult,
    AgentSpec,
    severity_meets_threshold,
)

log = get_logger(stage="agents.registry")


class AgentRegistry:
    """Registry of proactive repository agents (Phase 3 platform foundation)."""

    def __init__(self) -> None:
        self._specs: dict[str, AgentSpec] = {}

    def register(self, spec: AgentSpec, *, replace: bool = False) -> AgentSpec:
        name = (spec.name or "").strip()
        if not name:
            raise ValueError("agent name is required")
        if name in self._specs and not replace:
            raise ValueError(f"agent already registered: {name}")
        self._specs[name] = spec
        return spec

    def get(self, name: str) -> AgentSpec:
        try:
            return self._specs[name]
        except KeyError as exc:
            raise KeyError(f"unknown agent: {name}") from exc

    def has(self, name: str) -> bool:
        return name in self._specs

    def names(self) -> list[str]:
        return sorted(self._specs)

    def specs(self) -> list[AgentSpec]:
        return [self._specs[name] for name in self.names()]

    def run(self, name: str, context: AgentContext) -> AgentResult:
        spec = self.get(name)
        with span(
            f"health.agent.{name}",
            kind="internal",
            attributes={
                "agent.name": name,
                "agent.version": spec.version,
                "health.files": len(context.files),
                "health.use_llm": bool(context.use_llm and spec.supports_llm),
            },
        ) as active:
            result = spec.run(context)
            if result.agent != name:
                result.agent = name
            filtered = [
                draft
                for draft in result.findings
                if severity_meets_threshold(draft.severity, context.severity_threshold)
            ]
            result.findings = filtered
            set_span_attributes(
                active,
                {
                    "agent.findings": len(filtered),
                    "agent.errors": len(result.errors),
                },
            )
            log.bind(
                agent=name,
                findings=len(filtered),
                files=len(context.files),
            ).info("agent run completed")
            return result


registry = AgentRegistry()
_builtin_registered = False


def register_builtin_agents(
    target: AgentRegistry | None = None,
    *,
    replace: bool = False,
) -> AgentRegistry:
    global _builtin_registered
    active_registry = target or registry
    if target is registry and _builtin_registered and not replace:
        return active_registry
    from app.agents.health.agent import builtin_agent_specs

    for spec in builtin_agent_specs():
        if active_registry.has(spec.name) and not replace:
            continue
        active_registry.register(spec, replace=replace)
    if target is registry:
        _builtin_registered = True
    return active_registry


def get_registry() -> AgentRegistry:
    register_builtin_agents()
    return registry


def resolve_agent_names(requested: Iterable[str] | None) -> list[str]:
    active = get_registry()
    if requested is None:
        return active.names()
    names: list[str] = []
    for raw in requested:
        name = str(raw or "").strip()
        if not name:
            continue
        if name not in names:
            names.append(name)
    if not names:
        return active.names()
    unknown = [name for name in names if not active.has(name)]
    if unknown:
        raise ValueError(f"unknown agent(s): {', '.join(sorted(unknown))}")
    return names


__all__ = [
    "AgentRegistry",
    "get_registry",
    "register_builtin_agents",
    "registry",
    "resolve_agent_names",
]
