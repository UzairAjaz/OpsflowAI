"""Shared runtime for OpsFlow proactive agents."""

from __future__ import annotations

from app.agents.runtime.contracts import (
    CATEGORIES,
    FINDING_STATUSES,
    SEVERITIES,
    SEVERITY_RANK,
    AgentContext,
    AgentResult,
    AgentSpec,
    FindingDraft,
    RepoSnapshot,
    SourceFile,
)
from app.agents.runtime.registry import (
    AgentRegistry,
    get_registry,
    register_builtin_agents,
)

__all__ = [
    "CATEGORIES",
    "FINDING_STATUSES",
    "SEVERITIES",
    "SEVERITY_RANK",
    "AgentContext",
    "AgentRegistry",
    "AgentResult",
    "AgentSpec",
    "FindingDraft",
    "RepoSnapshot",
    "SourceFile",
    "get_registry",
    "register_builtin_agents",
]
