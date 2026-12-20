from __future__ import annotations

from app.agents.health.llm import run_llm_review
from app.agents.health.scanners.dependencies import scan_dependencies
from app.agents.health.scanners.python_ast import (
    scan_python_bug_risks,
    scan_unused_imports,
)
from app.agents.health.scanners.secrets import scan_secrets
from app.agents.health.scanners.security import scan_security
from app.agents.health.scanners.tests import scan_test_gaps
from app.agents.runtime.contracts import (
    AgentContext,
    AgentResult,
    AgentSpec,
    FindingDraft,
)


def run_repository_health(context: AgentContext) -> AgentResult:
    files = context.files
    unused = scan_unused_imports(files, agent="repository_health")
    bug_risks = scan_python_bug_risks(files, agent="repository_health")
    secrets = scan_secrets(files, agent="repository_health")
    deterministic = [*unused, *bug_risks, *secrets]

    hints_by_path: dict[str, list[str]] = {}
    for draft in deterministic:
        hints_by_path.setdefault(draft.file_path, []).append(
            f"{draft.rule_id}: {draft.title}"
        )

    llm_drafts: list[FindingDraft] = []
    llm_stats: dict = {}
    errors: list[str] = []
    if context.use_llm:
        llm_drafts, llm_stats = run_llm_review(
            context,
            files,
            hints_by_path=hints_by_path,
        )
        errors.extend(str(item) for item in llm_stats.get("llm_errors", []))

    findings = [*deterministic, *llm_drafts]
    return AgentResult(
        agent="repository_health",
        findings=findings,
        stats={
            "files_scanned": len(files),
            "python_files": len(context.python_files()),
            "deterministic_findings": len(deterministic),
            "unused_imports": len(unused),
            "bug_risks": len(bug_risks),
            "secrets": len(secrets),
            **llm_stats,
        },
        errors=errors,
    )


def run_security_review(context: AgentContext) -> AgentResult:
    findings = scan_security(context.files, agent="security_review")
    return AgentResult(
        agent="security_review",
        findings=findings,
        stats={
            "files_scanned": len(context.files),
            "security_findings": len(findings),
        },
    )


def run_dependency_audit(context: AgentContext) -> AgentResult:
    findings = scan_dependencies(context.files, agent="dependency_audit")
    return AgentResult(
        agent="dependency_audit",
        findings=findings,
        stats={
            "files_scanned": len(context.files),
            "dependency_findings": len(findings),
        },
    )


def run_test_gap(context: AgentContext) -> AgentResult:
    findings = scan_test_gaps(context.files, agent="test_gap")
    return AgentResult(
        agent="test_gap",
        findings=findings,
        stats={
            "files_scanned": len(context.files),
            "testing_findings": len(findings),
        },
    )


def builtin_agent_specs() -> list[AgentSpec]:
    return [
        AgentSpec(
            name="repository_health",
            description=(
                "Deterministic repository health checks (unused imports, bug "
                "risks, hardcoded secrets) plus optional LLM semantic review."
            ),
            version="1.0.0",
            run=run_repository_health,
            supports_llm=True,
            categories=("secret", "bug_risk", "unused_code", "tech_debt"),
        ),
        AgentSpec(
            name="security_review",
            description=(
                "Static security review for risky Python patterns (eval/exec, "
                "shell injection, unsafe deserialization, TLS verification, SQL)."
            ),
            version="1.0.0",
            run=run_security_review,
            categories=("security",),
        ),
        AgentSpec(
            name="dependency_audit",
            description=(
                "Checks requirements, package.json, and Dockerfiles for unpinned, "
                "wildcard, or plaintext-HTTP dependencies."
            ),
            version="1.0.0",
            run=run_dependency_audit,
            categories=("dependency", "security"),
        ),
        AgentSpec(
            name="test_gap",
            description=(
                "Heuristic test coverage gap and skipped-test review for Python "
                "repositories."
            ),
            version="1.0.0",
            run=run_test_gap,
            categories=("testing",),
        ),
    ]


__all__ = [
    "builtin_agent_specs",
    "run_dependency_audit",
    "run_repository_health",
    "run_security_review",
    "run_test_gap",
]
