from __future__ import annotations

import re
from dataclasses import dataclass

from app.agents.runtime.contracts import FindingDraft, SourceFile


@dataclass(frozen=True)
class SecretRule:
    rule_id: str
    pattern: re.Pattern[str]
    description: str
    title: str
    severity: str
    value_group: int = 0


SECRET_RULES: tuple[SecretRule, ...] = (
    SecretRule(
        rule_id="secret_private_key",
        pattern=re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
        description="a PEM private key header",
        title="Private key material committed to repository",
        severity="critical",
    ),
    SecretRule(
        rule_id="secret_aws_access_key",
        pattern=re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
        description="an AWS access key ID",
        title="Hardcoded AWS access key",
        severity="critical",
    ),
    SecretRule(
        rule_id="secret_github_token",
        pattern=re.compile(
            r"\b(?:gh[pousr]_[A-Za-z0-9_]{20,}|github_pat_[A-Za-z0-9_]{20,})\b"
        ),
        description="a GitHub access token",
        title="Hardcoded GitHub token",
        severity="high",
    ),
    SecretRule(
        rule_id="secret_slack_token",
        pattern=re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b"),
        description="a Slack token",
        title="Hardcoded Slack token",
        severity="high",
    ),
    SecretRule(
        rule_id="secret_stripe_key",
        pattern=re.compile(r"\b(?:sk|rk)_live_[A-Za-z0-9]{16,}\b"),
        description="a Stripe live secret key",
        title="Hardcoded Stripe live key",
        severity="critical",
    ),
    SecretRule(
        rule_id="secret_google_api_key",
        pattern=re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b"),
        description="a Google API key",
        title="Hardcoded Google API key",
        severity="high",
    ),
    SecretRule(
        rule_id="secret_jwt",
        pattern=re.compile(
            r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b"
        ),
        description="a JSON Web Token",
        title="Hardcoded JWT",
        severity="medium",
    ),
    SecretRule(
        rule_id="secret_assignment",
        pattern=re.compile(
            r"(?i)\b(password|passwd|pwd|secret|token|api[_-]?key|access[_-]?key|"
            r"auth[_-]?token|client[_-]?secret)\b\s*[:=]\s*(['\"])([^'\"]{6,})\2"
        ),
        description="a hardcoded credential assignment",
        title="Hardcoded credential",
        severity="high",
        value_group=3,
    ),
)

_PLACEHOLDER_VALUES = {
    "changeme",
    "change_me",
    "change-me",
    "your_secret_here",
    "your-secret-here",
    "your_api_key",
    "your-api-key",
    "your_token_here",
    "example",
    "password",
    "secret",
    "token",
    "dummy",
    "placeholder",
    "test",
    "testing",
    "none",
    "null",
    "sample",
}

_PLACEHOLDER_MARKERS = (
    "example",
    "placeholder",
    "dummy",
    "replace_me",
    "replace-me",
    "change_me",
    "change-me",
    "your_",
    "your-",
    "xxxx",
    "****",
)

_MASK = "***REDACTED***"


def _is_placeholder(value: str) -> bool:
    cleaned = (value or "").strip().strip("'\"").lower()
    if len(cleaned) < 6:
        return True
    if cleaned in _PLACEHOLDER_VALUES:
        return True
    if any(marker in cleaned for marker in _PLACEHOLDER_MARKERS):
        return True
    if cleaned.startswith(("${", "<", "%(", "{{")):
        return True
    if set(cleaned) <= {"x", "*", ".", "-", "_", "0"}:
        return True
    return False


def _matches(line: str) -> list[tuple[SecretRule, re.Match[str]]]:
    found: list[tuple[SecretRule, re.Match[str]]] = []
    for rule in SECRET_RULES:
        for match in rule.pattern.finditer(line):
            value = match.group(rule.value_group)
            if rule.value_group and _is_placeholder(value):
                continue
            found.append((rule, match))
    return found


def line_has_secret(line: str) -> bool:
    return bool(_matches(line))


def diff_added_lines_contain_secret(diff: str) -> bool:
    for line in (diff or "").splitlines():
        if line.startswith("+") and not line.startswith("+++"):
            if line_has_secret(line[1:]):
                return True
    return False


def _masked_excerpt(line: str, matches: list[tuple[SecretRule, re.Match[str]]]) -> str:
    spans: list[tuple[int, int]] = []
    for _rule, match in matches:
        start, end = match.span()
        if end > start and all(
            end <= existing_start or start >= existing_end
            for existing_start, existing_end in spans
        ):
            spans.append((start, end))
    if not spans:
        return line.strip()[:300]
    spans.sort()
    pieces: list[str] = []
    cursor = 0
    for start, end in spans:
        pieces.append(line[cursor:start])
        pieces.append(_MASK)
        cursor = end
    pieces.append(line[cursor:])
    return "".join(pieces).strip()[:300]


def scan_secrets(
    files: list[SourceFile],
    *,
    agent: str = "repository_health",
) -> list[FindingDraft]:
    findings: list[FindingDraft] = []
    for source in files:
        if not source.content:
            continue
        for line_number, line in enumerate(source.content.splitlines(), start=1):
            matches = _matches(line)
            if not matches:
                continue
            # De-duplicate by rule while preserving the redacted line evidence.
            seen_rules: set[str] = set()
            masked_excerpt = _masked_excerpt(line, matches)
            for rule, match in matches:
                if rule.rule_id in seen_rules:
                    continue
                seen_rules.add(rule.rule_id)
                findings.append(
                    FindingDraft(
                        rule_id=rule.rule_id,
                        category="secret",
                        severity=rule.severity,
                        title=rule.title,
                        explanation=(
                            f"Found {rule.description} hardcoded at "
                            f"{source.path}:{line_number}. Move it to an "
                            "environment variable or secret manager, and rotate "
                            "the credential if it was ever committed."
                        ),
                        file_path=source.path,
                        line_start=line_number,
                        line_end=line_number,
                        evidence=masked_excerpt or f"{rule.rule_id}@{line_number}",
                        evidence_data={
                            "excerpt": masked_excerpt,
                            "match_type": rule.rule_id,
                            "line": line_number,
                            "discriminator": rule.rule_id,
                        },
                        suggested_fix=(
                            "Load this value from environment variables or a "
                            "secret manager and rotate the leaked credential."
                        ),
                        auto_fixable=False,
                        confidence=0.95,
                        source="deterministic",
                        agent=agent,
                    )
                )
    return findings


__all__ = [
    "SECRET_RULES",
    "diff_added_lines_contain_secret",
    "line_has_secret",
    "scan_secrets",
]
