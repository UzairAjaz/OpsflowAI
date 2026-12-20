from __future__ import annotations

import ast
from typing import Any

AUTO_FIX_RULES = frozenset({"unused_import"})


class FixerError(RuntimeError):
    pass


def _format_alias(alias: ast.alias) -> str:
    return f"{alias.name} as {alias.asname}" if alias.asname else alias.name


def _alias_matches(alias: ast.alias, *, alias_name: str, asname: str | None) -> bool:
    return alias.name == alias_name and (alias.asname or None) == (asname or None)


def fix_unused_import(content: str, evidence: dict[str, Any]) -> str:
    """Remove one unused top-level import statement or alias from Python source."""
    lineno = evidence.get("lineno")
    alias_name = str(evidence.get("alias_name") or "")
    asname = evidence.get("asname")
    import_kind = str(evidence.get("import_kind") or "")
    if not isinstance(lineno, int) or lineno < 1 or not alias_name:
        raise FixerError("missing import location metadata")

    try:
        tree = ast.parse(content)
    except SyntaxError as exc:
        raise FixerError(f"source does not parse: {exc}") from exc

    lines = content.splitlines(keepends=True)
    target_node: ast.Import | ast.ImportFrom | None = None
    target_alias_index: int | None = None
    for node in tree.body:
        if not isinstance(node, (ast.Import, ast.ImportFrom)):
            continue
        if node.lineno != lineno:
            continue
        if import_kind == "import" and not isinstance(node, ast.Import):
            continue
        if import_kind == "from" and not isinstance(node, ast.ImportFrom):
            continue
        for index, alias in enumerate(node.names):
            if _alias_matches(alias, alias_name=alias_name, asname=asname):
                target_node = node
                target_alias_index = index
                break
        if target_node is not None:
            break

    if target_node is None or target_alias_index is None:
        raise FixerError("target import could not be located in the file")

    start_line = target_node.lineno
    end_line = getattr(target_node, "end_lineno", start_line) or start_line
    start_index = start_line - 1
    end_index = end_line
    if start_index < 0 or end_index > len(lines):
        raise FixerError("import location is outside the file")

    statement_text = "".join(lines[start_index:end_index])
    if not statement_text.strip():
        raise FixerError("import statement is empty")
    first_line_prefix = lines[start_index][: getattr(target_node, "col_offset", 0)]
    if first_line_prefix.strip():
        raise FixerError("import shares a line with other code")
    last_line = lines[end_index - 1].rstrip("\r\n")
    end_col = getattr(target_node, "end_col_offset", len(last_line)) or 0
    trailing = last_line[end_col:].strip()
    if trailing and not trailing.startswith("#"):
        raise FixerError("import shares a line with other code")

    if len(target_node.names) == 1:
        replacement_lines: list[str] = []
    else:
        remaining = [
            alias
            for index, alias in enumerate(target_node.names)
            if index != target_alias_index
        ]
        indent = first_line_prefix
        if isinstance(target_node, ast.ImportFrom):
            dots = "." * (target_node.level or 0)
            module = f"{dots}{target_node.module or ''}"
            names = ", ".join(_format_alias(alias) for alias in remaining)
            statement = f"from {module} import {names}"
        else:
            names = ", ".join(_format_alias(alias) for alias in remaining)
            statement = f"import {names}"
        replacement_lines = [f"{indent}{statement}\n"]

    updated = "".join(lines[:start_index] + replacement_lines + lines[end_index:])
    try:
        ast.parse(updated)
    except SyntaxError as exc:
        raise FixerError(f"generated fix does not parse: {exc}") from exc
    if updated == content:
        raise FixerError("fix produced no change")
    return updated


def apply_deterministic_fix(
    rule_id: str,
    original_content: str,
    evidence: dict[str, Any] | None,
) -> str:
    rule = str(rule_id or "").strip()
    if rule not in AUTO_FIX_RULES:
        raise FixerError(f"rule {rule!r} is not in the deterministic auto-fix allowlist")
    if rule == "unused_import":
        return fix_unused_import(original_content, dict(evidence or {}))
    raise FixerError(f"no deterministic fixer registered for rule {rule!r}")


__all__ = [
    "AUTO_FIX_RULES",
    "FixerError",
    "apply_deterministic_fix",
    "fix_unused_import",
]
