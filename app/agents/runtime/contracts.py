from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

SEVERITIES = ("low", "medium", "high", "critical")
SEVERITY_RANK = {name: index for index, name in enumerate(SEVERITIES)}
CATEGORIES = (
    "secret",
    "security",
    "bug_risk",
    "unused_code",
    "tech_debt",
    "dependency",
    "testing",
)
FINDING_STATUSES = ("open", "pr_opened", "ignored", "resolved")

DEFAULT_SEVERITY_THRESHOLD = "low"


def severity_rank(value: str | None) -> int:
    return SEVERITY_RANK.get((value or "").strip().lower(), 0)


def severity_meets_threshold(severity: str, threshold: str | None) -> bool:
    if not threshold:
        return True
    return severity_rank(severity) >= severity_rank(threshold)


@dataclass
class SourceFile:
    path: str
    content: str
    blob_sha: str = ""
    size: int = 0

    def __post_init__(self) -> None:
        if not self.size:
            self.size = len(self.content.encode("utf-8", errors="replace"))


@dataclass
class RepoSnapshot:
    branch: str
    commit_sha: str
    files: list[SourceFile] = field(default_factory=list)
    skipped: int = 0
    skipped_reasons: dict[str, int] = field(default_factory=dict)
    source: str = "github_api"
    tree_truncated: bool = False

    def file_map(self) -> dict[str, SourceFile]:
        return {item.path: item for item in self.files}


@dataclass
class FindingDraft:
    rule_id: str
    category: str
    severity: str
    title: str
    explanation: str
    file_path: str
    line_start: int | None = None
    line_end: int | None = None
    evidence: str = ""
    evidence_data: dict[str, Any] = field(default_factory=dict)
    suggested_fix: str | None = None
    auto_fixable: bool = False
    confidence: float = 1.0
    source: str = "deterministic"
    agent: str = "repository_health"


@dataclass
class AgentContext:
    tenant_id: str
    mapping_id: str
    repo_full_name: str
    repo_path: str
    branch: str
    commit_sha: str
    files: list[SourceFile]
    excluded_paths: list[str] = field(default_factory=list)
    severity_threshold: str = DEFAULT_SEVERITY_THRESHOLD
    use_llm: bool = False
    model_name: str = ""
    session: Any = None
    github_client: Any = None
    started_at: float | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    def python_files(self) -> list[SourceFile]:
        return [item for item in self.files if item.path.lower().endswith(".py")]

    def file_by_path(self) -> dict[str, SourceFile]:
        return {item.path: item for item in self.files}


@dataclass
class AgentResult:
    agent: str
    findings: list[FindingDraft] = field(default_factory=list)
    stats: dict[str, Any] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class AgentSpec:
    name: str
    description: str
    version: str
    run: Callable[[AgentContext], AgentResult]
    supports_llm: bool = False
    categories: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "version": self.version,
            "supports_llm": self.supports_llm,
            "categories": list(self.categories),
        }


__all__ = [
    "CATEGORIES",
    "DEFAULT_SEVERITY_THRESHOLD",
    "FINDING_STATUSES",
    "SEVERITIES",
    "SEVERITY_RANK",
    "AgentContext",
    "AgentResult",
    "AgentSpec",
    "FindingDraft",
    "RepoSnapshot",
    "SourceFile",
    "severity_meets_threshold",
    "severity_rank",
]
