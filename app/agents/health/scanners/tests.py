from __future__ import annotations

import ast
import re

from app.agents.runtime.contracts import FindingDraft, SourceFile

_TEST_NAME_RE = re.compile(r"^(test_.*|.*_test)\.py$")
_MAX_MODULE_FINDINGS = 20
_MAX_SKIP_FINDINGS = 20


def _is_test_file(path: str) -> bool:
    return bool(_TEST_NAME_RE.match(path.rsplit("/", 1)[-1]))


def _dotted_decorator(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        base = _dotted_decorator(node.value)
        return f"{base}.{node.attr}" if base else node.attr
    if isinstance(node, ast.Call):
        return _dotted_decorator(node.func)
    return ""


def _is_skip_decorator(node: ast.AST) -> bool:
    name = _dotted_decorator(node)
    lowered = name.lower()
    return any(
        marker in lowered
        for marker in ("skip", "skipif", "xfail", "expectedfailure")
    )


def _line_excerpt(content: str, line: int | None) -> str:
    if not line:
        return ""
    lines = content.splitlines()
    if 1 <= line <= len(lines):
        return lines[line - 1].strip()[:300]
    return ""


def scan_test_gaps(
    files: list[SourceFile],
    *,
    agent: str = "test_gap",
) -> list[FindingDraft]:
    findings: list[FindingDraft] = []
    test_files = [item for item in files if _is_test_file(item.path)]
    test_contents = [
        (item.path, item.content)
        for item in test_files
        if item.path.lower().endswith(".py")
    ]
    test_stems = {
        item.path.rsplit("/", 1)[-1].rsplit(".", 1)[0] for item in test_files
    }
    combined_test_text = "\n".join(content for _path, content in test_contents)

    module_findings = 0
    for source in files:
        if module_findings >= _MAX_MODULE_FINDINGS:
            break
        if not source.path.lower().endswith(".py"):
            continue
        if _is_test_file(source.path):
            continue
        basename = source.path.rsplit("/", 1)[-1]
        stem = basename[:-3]
        if stem in {"__init__", "conftest", "setup", "manage"}:
            continue
        try:
            tree = ast.parse(source.content, filename=source.path)
        except SyntaxError:
            continue
        top_defs = [
            node
            for node in tree.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
        ]
        if not top_defs:
            continue
        if f"test_{stem}" in test_stems or f"{stem}_test" in test_stems:
            continue
        if re.search(rf"\b{re.escape(stem)}\b", combined_test_text):
            continue
        first = top_defs[0]
        line = getattr(first, "lineno", 1) or 1
        excerpt = _line_excerpt(source.content, line)
        definitions = [getattr(item, "name", "") for item in top_defs][:10]
        findings.append(
            FindingDraft(
                rule_id="missing_tests",
                category="testing",
                severity="low",
                title=f"No tests reference module '{stem}'",
                explanation=(
                    f"Module {source.path} defines {len(top_defs)} top-level "
                    f"function(s)/class(es) but no test file references '{stem}'."
                ),
                file_path=source.path,
                line_start=line,
                line_end=line,
                evidence=excerpt or source.path,
                evidence_data={
                    "excerpt": excerpt,
                    "module": stem,
                    "definitions": definitions,
                    "discriminator": source.path,
                },
                suggested_fix=(
                    f"Add focused tests for {source.path} (for example "
                    f"tests/test_{stem}.py)."
                ),
                auto_fixable=False,
                confidence=0.55,
                source="deterministic",
                agent=agent,
            )
        )
        module_findings += 1

    skip_findings = 0
    for path, content in test_contents:
        if skip_findings >= _MAX_SKIP_FINDINGS:
            break
        try:
            tree = ast.parse(content, filename=path)
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                continue
            decorators = list(getattr(node, "decorator_list", []) or [])
            for decorator in decorators:
                if not _is_skip_decorator(decorator):
                    continue
                line = getattr(decorator, "lineno", getattr(node, "lineno", 1)) or 1
                excerpt = _line_excerpt(content, line)
                findings.append(
                    FindingDraft(
                        rule_id="skipped_test",
                        category="testing",
                        severity="low",
                        title=f"Skipped test: {node.name}",
                        explanation=(
                            f"Test '{node.name}' in {path}:{line} is disabled with "
                            "a skip/xfail decorator, reducing regression coverage."
                        ),
                        file_path=path,
                        line_start=line,
                        line_end=line,
                        evidence=excerpt,
                        evidence_data={
                            "excerpt": excerpt,
                            "test": node.name,
                            "discriminator": f"{path}:{node.name}",
                        },
                        suggested_fix="Re-enable the test or document why it is skipped.",
                        auto_fixable=False,
                        confidence=0.8,
                        source="deterministic",
                        agent=agent,
                    )
                )
                skip_findings += 1
                break
            if skip_findings >= _MAX_SKIP_FINDINGS:
                break
    return findings


__all__ = ["scan_test_gaps"]
