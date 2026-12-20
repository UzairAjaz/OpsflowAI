from __future__ import annotations

import ast
import re

from app.agents.runtime.contracts import FindingDraft, SourceFile


def _line_excerpt(content: str, line_start: int | None, line_end: int | None = None) -> str:
    if not line_start:
        return ""
    lines = content.splitlines()
    start = max(1, line_start)
    end = max(start, line_end or line_start)
    excerpt = "\n".join(lines[start - 1 : end]).strip()
    return excerpt[:300]


def _line_text(content: str, line_number: int) -> str:
    lines = content.splitlines()
    if 1 <= line_number <= len(lines):
        return lines[line_number - 1]
    return ""


def _has_noqa(content: str, line_start: int, line_end: int) -> bool:
    for number in range(line_start, line_end + 1):
        line = _line_text(content, number).lower()
        if "noqa" in line or "# type: ignore" in line:
            return True
    return False


def _parent_map(tree: ast.AST) -> dict[ast.AST, ast.AST]:
    parents: dict[ast.AST, ast.AST] = {}

    def walk(node: ast.AST, parent: ast.AST | None) -> None:
        if parent is not None:
            parents[node] = parent
        for child in ast.iter_child_nodes(node):
            walk(child, node)

    walk(tree, None)
    return parents


def _collect_used_names(tree: ast.AST) -> set[str]:
    used: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
            used.add(node.id)
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            value = node.value
            for target in targets:
                if (
                    isinstance(target, ast.Name)
                    and target.id == "__all__"
                    and isinstance(value, (ast.List, ast.Tuple, ast.Set))
                ):
                    for element in value.elts:
                        if isinstance(element, ast.Constant) and isinstance(
                            element.value, str
                        ):
                            used.add(element.value)
    return used


def _future_annotations_enabled(tree: ast.Module) -> bool:
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.ImportFrom)
            and node.module == "__future__"
            and any(alias.name == "annotations" for alias in node.names)
        ):
            return True
    return False


def scan_unused_imports(
    files: list[SourceFile],
    *,
    agent: str = "repository_health",
) -> list[FindingDraft]:
    findings: list[FindingDraft] = []
    for source in files:
        if not source.path.lower().endswith(".py"):
            continue
        if source.path.rsplit("/", 1)[-1] == "__init__.py":
            # Package initialisers commonly re-export imports.
            continue
        if not source.content.strip():
            continue
        try:
            tree = ast.parse(source.content, filename=source.path)
        except SyntaxError:
            continue

        parents = _parent_map(tree)
        used = _collect_used_names(tree)
        future_annotations = _future_annotations_enabled(tree)

        for node in ast.walk(tree):
            if not isinstance(node, (ast.Import, ast.ImportFrom)):
                continue
            start_line = getattr(node, "lineno", 0) or 0
            end_line = getattr(node, "end_lineno", start_line) or start_line
            if _has_noqa(source.content, start_line, end_line):
                continue
            parent = parents.get(node)
            top_level = isinstance(parent, ast.Module)
            if isinstance(node, ast.ImportFrom) and node.module == "__future__":
                continue

            for alias_index, alias in enumerate(node.names):
                if isinstance(node, ast.ImportFrom) and alias.name == "*":
                    continue
                if isinstance(node, ast.Import):
                    module = alias.name
                    bound_name = alias.asname or alias.name.split(".")[0]
                    import_kind = "import"
                else:
                    module = "." * (node.level or 0) + (node.module or "")
                    bound_name = alias.asname or alias.name
                    import_kind = "from"
                if bound_name in used:
                    continue
                if future_annotations and re.search(
                    rf"\b{re.escape(bound_name)}\b", source.content
                ):
                    continue

                excerpt = _line_excerpt(source.content, start_line, end_line)
                display = alias.name if alias.asname else bound_name
                findings.append(
                    FindingDraft(
                        rule_id="unused_import",
                        category="unused_code",
                        severity="low",
                        title=f"Unused import '{display}'",
                        explanation=(
                            f"Import '{display}' in {source.path} is never "
                            "referenced in this module."
                        ),
                        file_path=source.path,
                        line_start=start_line,
                        line_end=end_line,
                        evidence=excerpt,
                        evidence_data={
                            "excerpt": excerpt,
                            "import_kind": import_kind,
                            "module": module,
                            "alias_name": alias.name,
                            "asname": alias.asname,
                            "bound_name": bound_name,
                            "alias_index": alias_index,
                            "lineno": start_line,
                            "end_lineno": end_line,
                            "discriminator": bound_name,
                        },
                        suggested_fix=f"Remove the unused import '{display}'.",
                        auto_fixable=top_level,
                        confidence=0.9,
                        source="deterministic",
                        agent=agent,
                    )
                )
    return findings


def _is_mutable_default(node: ast.AST) -> bool:
    if isinstance(node, (ast.List, ast.Dict, ast.Set)):
        return True
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
        return node.func.id in {"list", "dict", "set"}
    return False


def scan_python_bug_risks(
    files: list[SourceFile],
    *,
    agent: str = "repository_health",
) -> list[FindingDraft]:
    findings: list[FindingDraft] = []
    for source in files:
        if not source.path.lower().endswith(".py"):
            continue
        if not source.content.strip():
            continue
        try:
            tree = ast.parse(source.content, filename=source.path)
        except SyntaxError:
            continue

        for node in ast.walk(tree):
            if isinstance(node, ast.ExceptHandler) and node.type is None:
                line = getattr(node, "lineno", 1)
                excerpt = _line_excerpt(source.content, line)
                findings.append(
                    FindingDraft(
                        rule_id="bare_except",
                        category="bug_risk",
                        severity="medium",
                        title="Bare except clause",
                        explanation=(
                            f"A bare 'except:' at {source.path}:{line} catches "
                            "BaseException including KeyboardInterrupt/SystemExit "
                            "and can hide real failures."
                        ),
                        file_path=source.path,
                        line_start=line,
                        line_end=line,
                        evidence=excerpt,
                        evidence_data={"excerpt": excerpt, "line": line},
                        suggested_fix=(
                            "Catch a specific exception type and handle or log it."
                        ),
                        auto_fixable=False,
                        confidence=0.95,
                        source="deterministic",
                        agent=agent,
                    )
                )
                if node.body and all(isinstance(stmt, ast.Pass) for stmt in node.body):
                    findings.append(
                        FindingDraft(
                            rule_id="silent_except_pass",
                            category="bug_risk",
                            severity="medium",
                            title="Exception silently swallowed",
                            explanation=(
                                f"Exception handler at {source.path}:{line} only "
                                "executes 'pass', hiding errors from operators."
                            ),
                            file_path=source.path,
                            line_start=line,
                            line_end=getattr(node, "end_lineno", line) or line,
                            evidence=_line_excerpt(
                                source.content,
                                line,
                                getattr(node, "end_lineno", line) or line,
                            ),
                            evidence_data={"excerpt": excerpt, "line": line},
                            suggested_fix=(
                                "Log the exception or narrow the handler to the "
                                "expected failure mode."
                            ),
                            auto_fixable=False,
                            confidence=0.9,
                            source="deterministic",
                            agent=agent,
                        )
                    )

            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                defaults = list(node.args.defaults or [])
                positional = list(node.args.args or [])
                offset = max(0, len(positional) - len(defaults))
                pairs: list[tuple[str, ast.AST]] = []
                for index, default in enumerate(defaults):
                    arg = positional[offset + index] if offset + index < len(positional) else None
                    pairs.append((arg.arg if arg is not None else f"arg{index}", default))
                for arg, default in zip(node.args.kwonlyargs or [], node.args.kw_defaults or []):
                    if default is not None:
                        pairs.append((arg.arg, default))
                for arg_name, default in pairs:
                    if not _is_mutable_default(default):
                        continue
                    line = getattr(default, "lineno", getattr(node, "lineno", 1))
                    excerpt = _line_excerpt(
                        source.content,
                        line,
                        getattr(default, "end_lineno", line) or line,
                    )
                    findings.append(
                        FindingDraft(
                            rule_id="mutable_default",
                            category="bug_risk",
                            severity="medium",
                            title=f"Mutable default argument in '{node.name}'",
                            explanation=(
                                f"Function '{node.name}' at {source.path}:{line} "
                                f"uses a mutable default for parameter "
                                f"'{arg_name}', which is shared across calls."
                            ),
                            file_path=source.path,
                            line_start=line,
                            line_end=getattr(default, "end_lineno", line) or line,
                            evidence=excerpt,
                            evidence_data={
                                "excerpt": excerpt,
                                "argument": arg_name,
                                "function": node.name,
                                "discriminator": f"{node.name}:{arg_name}",
                            },
                            suggested_fix=(
                                "Default the parameter to None and create the "
                                "mutable object inside the function body."
                            ),
                            auto_fixable=False,
                            confidence=0.95,
                            source="deterministic",
                            agent=agent,
                        )
                    )
    return findings


def scan_python_ast(
    files: list[SourceFile],
    *,
    agent: str = "repository_health",
) -> list[FindingDraft]:
    return [
        *scan_unused_imports(files, agent=agent),
        *scan_python_bug_risks(files, agent=agent),
    ]


__all__ = [
    "scan_python_ast",
    "scan_python_bug_risks",
    "scan_unused_imports",
]
