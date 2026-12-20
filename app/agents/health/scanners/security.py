from __future__ import annotations

import ast
import re

from app.agents.runtime.contracts import FindingDraft, SourceFile

_SQL_KEYWORDS = re.compile(
    r"(?i)\b(select|insert|update|delete|replace|where|from|join)\b"
)
_WEAK_HASHES = {"md5", "sha1"}


def _dotted_name(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        base = _dotted_name(node.value)
        return f"{base}.{node.attr}" if base else node.attr
    if isinstance(node, ast.Call):
        return _dotted_name(node.func)
    return ""


def _line_excerpt(content: str, line_start: int | None, line_end: int | None = None) -> str:
    if not line_start:
        return ""
    lines = content.splitlines()
    start = max(1, line_start)
    end = max(start, line_end or line_start)
    return "\n".join(lines[start - 1 : end]).strip()[:300]


def _has_noqa(content: str, line_start: int, line_end: int) -> bool:
    lines = content.splitlines()
    for number in range(max(1, line_start), max(line_start, line_end) + 1):
        if 1 <= number <= len(lines):
            lowered = lines[number - 1].lower()
            if "noqa" in lowered or "# type: ignore" in lowered:
                return True
    return False


def _keyword(call: ast.Call, name: str) -> ast.AST | None:
    for keyword in call.keywords:
        if keyword.arg == name:
            return keyword.value
    return None


def _is_false(node: ast.AST | None) -> bool:
    return isinstance(node, ast.Constant) and node.value is False


def _is_true(node: ast.AST | None) -> bool:
    return isinstance(node, ast.Constant) and node.value is True


def _is_safe_yaml_loader(node: ast.AST | None) -> bool:
    if node is None:
        return False
    name = _dotted_name(node)
    return name.rsplit(".", 1)[-1] in {"SafeLoader", "CSafeLoader", "BaseLoader"}


def _is_string_built(node: ast.AST | None) -> bool:
    if node is None:
        return False
    if isinstance(node, ast.JoinedStr):
        return True
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Mod, ast.Add)):
        left = node.left
        return isinstance(left, (ast.Constant, ast.JoinedStr, ast.Name, ast.Attribute))
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
        if node.func.attr == "format":
            return True
    return False


def _contains_sql(node: ast.AST | None) -> bool:
    if node is None:
        return False
    for child in ast.walk(node):
        if isinstance(child, ast.Constant) and isinstance(child.value, str):
            if _SQL_KEYWORDS.search(child.value):
                return True
    return False


def scan_security(
    files: list[SourceFile],
    *,
    agent: str = "security_review",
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
            if not isinstance(node, ast.Call):
                continue
            line = getattr(node, "lineno", 1) or 1
            end_line = getattr(node, "end_lineno", line) or line
            if _has_noqa(source.content, line, end_line):
                continue
            dotted = _dotted_name(node.func)
            short = dotted.rsplit(".", 1)[-1] if dotted else ""
            excerpt = _line_excerpt(source.content, line, end_line)

            def add(
                rule_id: str,
                severity: str,
                title: str,
                explanation: str,
                suggested_fix: str,
                confidence: float = 0.9,
                discriminator: str = "",
            ) -> None:
                findings.append(
                    FindingDraft(
                        rule_id=rule_id,
                        category="security",
                        severity=severity,
                        title=title,
                        explanation=f"{explanation} ({source.path}:{line})",
                        file_path=source.path,
                        line_start=line,
                        line_end=end_line,
                        evidence=excerpt,
                        evidence_data={
                            "excerpt": excerpt,
                            "call": dotted or short,
                            "line": line,
                            "discriminator": discriminator,
                        },
                        suggested_fix=suggested_fix,
                        auto_fixable=False,
                        confidence=confidence,
                        source="deterministic",
                        agent=agent,
                    )
                )

            if dotted in {"eval", "exec", "builtins.eval", "builtins.exec"}:
                add(
                    "eval_exec",
                    "high",
                    "Dynamic code execution via eval/exec",
                    "eval/exec executes arbitrary code and is dangerous with untrusted input.",
                    "Replace eval/exec with explicit parsing or dispatch logic.",
                )
            elif dotted in {"os.system", "os.popen"}:
                add(
                    "os_command_execution",
                    "high",
                    "Shell command execution via os.system/os.popen",
                    "os.system/os.popen invoke a shell and are prone to command injection.",
                    "Use subprocess.run with an argument list and shell=False.",
                )
            elif short in {"run", "call", "check_call", "check_output", "Popen"} and _is_true(
                _keyword(node, "shell")
            ):
                add(
                    "subprocess_shell_true",
                    "high",
                    "subprocess call uses shell=True",
                    "shell=True allows shell injection when arguments contain user input.",
                    "Pass an argv list and keep shell=False.",
                )
            elif dotted in {"yaml.load", "yaml.load_all"} and not _is_safe_yaml_loader(
                _keyword(node, "Loader")
            ):
                add(
                    "unsafe_yaml_load",
                    "high",
                    "Unsafe yaml.load without SafeLoader",
                    "yaml.load can instantiate arbitrary Python objects unless a safe loader is used.",
                    "Use yaml.safe_load or pass Loader=yaml.SafeLoader.",
                )
            elif _is_false(_keyword(node, "verify")):
                add(
                    "requests_verify_false",
                    "high",
                    "TLS certificate verification disabled",
                    "verify=False disables TLS certificate validation and allows man-in-the-middle attacks.",
                    "Remove verify=False and configure trusted certificates instead.",
                )
            elif dotted in {"hashlib.md5", "hashlib.sha1"} or (
                dotted == "hashlib.new"
                and node.args
                and isinstance(node.args[0], ast.Constant)
                and isinstance(node.args[0].value, str)
                and node.args[0].value.lower() in _WEAK_HASHES
            ):
                add(
                    "weak_hash",
                    "medium",
                    "Weak cryptographic hash algorithm",
                    "MD5/SHA-1 are unsuitable for security-sensitive hashing.",
                    "Use SHA-256+ or a password hashing function such as argon2/bcrypt.",
                    confidence=0.85,
                )
            elif dotted in {
                "pickle.load",
                "pickle.loads",
                "cPickle.load",
                "cPickle.loads",
            }:
                add(
                    "unsafe_pickle_load",
                    "high",
                    "Unsafe pickle deserialization",
                    "pickle.loads can execute arbitrary code when deserializing untrusted data.",
                    "Use JSON or another safe serialization format for untrusted data.",
                )
            elif _is_true(_keyword(node, "debug")):
                add(
                    "debug_mode_enabled",
                    "medium",
                    "Debug mode enabled in code",
                    "debug=True can expose stack traces and interactive debuggers in production.",
                    "Drive debug mode from an explicit non-production environment setting.",
                    confidence=0.7,
                )
            elif short in {"execute", "executemany"} and node.args:
                first = node.args[0]
                if _is_string_built(first) and _contains_sql(first):
                    add(
                        "sql_string_interpolation",
                        "high",
                        "SQL query built with string interpolation",
                        "Interpolating values into SQL strings can allow SQL injection.",
                        "Use parameterized queries with bound placeholders.",
                        confidence=0.75,
                    )
    return findings


__all__ = ["scan_security"]
