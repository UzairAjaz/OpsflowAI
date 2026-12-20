from __future__ import annotations

import json
import re
from typing import Any

from app.agents.runtime.contracts import FindingDraft, SourceFile

_REQUIREMENT_NAME = re.compile(r"^([A-Za-z0-9_.-]+)(\[[^\]]*\])?\s*(.*)$")


def _draft(
    *,
    agent: str,
    rule_id: str,
    category: str,
    severity: str,
    title: str,
    explanation: str,
    file_path: str,
    line: int,
    excerpt: str,
    suggested_fix: str,
    discriminator: str = "",
    extra: dict[str, Any] | None = None,
    confidence: float = 0.85,
) -> FindingDraft:
    evidence_data: dict[str, Any] = {
        "excerpt": excerpt[:300],
        "line": line,
        "discriminator": discriminator,
    }
    if extra:
        evidence_data.update(extra)
    return FindingDraft(
        rule_id=rule_id,
        category=category,
        severity=severity,
        title=title,
        explanation=f"{explanation} ({file_path}:{line})",
        file_path=file_path,
        line_start=line,
        line_end=line,
        evidence=excerpt[:300],
        evidence_data=evidence_data,
        suggested_fix=suggested_fix,
        auto_fixable=False,
        confidence=confidence,
        source="deterministic",
        agent=agent,
    )


def _scan_requirements(
    source: SourceFile, *, agent: str
) -> list[FindingDraft]:
    findings: list[FindingDraft] = []
    for line_number, raw_line in enumerate(source.content.splitlines(), start=1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        excerpt = line
        lowered = line.lower()
        if lowered.startswith("--trusted-host"):
            findings.append(
                _draft(
                    agent=agent,
                    rule_id="dependency_trusted_host",
                    category="security",
                    severity="medium",
                    title="pip --trusted-host disables TLS verification",
                    explanation=(
                        "Using --trusted-host bypasses TLS certificate checks for "
                        "package downloads."
                    ),
                    file_path=source.path,
                    line=line_number,
                    excerpt=excerpt,
                    suggested_fix="Remove --trusted-host and use a proper CA bundle.",
                    discriminator=line[:120],
                )
            )
            continue
        if (
            lowered.startswith(("-i ", "--index-url", "--extra-index-url"))
            and "http://" in lowered
        ):
            findings.append(
                _draft(
                    agent=agent,
                    rule_id="dependency_insecure_index",
                    category="security",
                    severity="high",
                    title="Package index uses plaintext HTTP",
                    explanation=(
                        "Dependencies are fetched over an unencrypted HTTP index, "
                        "allowing package tampering."
                    ),
                    file_path=source.path,
                    line=line_number,
                    excerpt=excerpt,
                    suggested_fix="Use an HTTPS package index URL.",
                    discriminator=line[:120],
                )
            )
            continue
        if line.startswith(("-r ", "--requirement", "-c ", "--constraint")):
            continue
        if line.startswith(("-e ", "--editable")):
            if "http://" in lowered:
                findings.append(
                    _draft(
                        agent=agent,
                        rule_id="dependency_insecure_url",
                        category="security",
                        severity="high",
                        title="Dependency installed from plaintext HTTP URL",
                        explanation="Editable dependency is fetched over unencrypted HTTP.",
                        file_path=source.path,
                        line=line_number,
                        excerpt=excerpt,
                        suggested_fix="Use an HTTPS or pinned VCS source.",
                        discriminator=line[:120],
                    )
                )
            continue
        if "http://" in lowered or "git+http://" in lowered:
            findings.append(
                _draft(
                    agent=agent,
                    rule_id="dependency_insecure_url",
                    category="security",
                    severity="high",
                    title="Dependency uses plaintext HTTP URL",
                    explanation="Dependency is fetched over unencrypted HTTP.",
                    file_path=source.path,
                    line=line_number,
                    excerpt=excerpt,
                    suggested_fix="Use HTTPS with a pinned commit or version.",
                    discriminator=line[:120],
                )
            )
            continue
        if line.startswith(("-", ".", "/")):
            continue
        match = _REQUIREMENT_NAME.match(line)
        if not match:
            continue
        name, extras, spec = match.group(1), match.group(2) or "", match.group(3).strip()
        spec_without_marker = spec.split(";", 1)[0].strip()
        if spec_without_marker.startswith("#"):
            spec_without_marker = ""
        pinned = "==" in spec_without_marker or "===" in spec_without_marker
        if not pinned:
            findings.append(
                _draft(
                    agent=agent,
                    rule_id="dependency_unpinned",
                    category="dependency",
                    severity="low",
                    title=f"Unpinned dependency: {name}",
                    explanation=(
                        f"Dependency '{name}{extras}' is not pinned to an exact "
                        "version, so builds are not reproducible."
                    ),
                    file_path=source.path,
                    line=line_number,
                    excerpt=excerpt,
                    suggested_fix=f"Pin '{name}' to an exact version with '=='.",
                    discriminator=f"{name}{extras}",
                    extra={"package": name},
                    confidence=0.8,
                )
            )
    return findings


def _line_for_key(content: str, key: str, fallback: int = 1) -> int:
    needle = f'"{key}"'
    for number, line in enumerate(content.splitlines(), start=1):
        if needle in line:
            return number
    return fallback


def _scan_package_json(source: SourceFile, *, agent: str) -> list[FindingDraft]:
    findings: list[FindingDraft] = []
    try:
        payload = json.loads(source.content)
    except (TypeError, ValueError):
        return findings
    if not isinstance(payload, dict):
        return findings
    lines = source.content.splitlines()
    for section in ("dependencies", "devDependencies", "optionalDependencies"):
        deps = payload.get(section)
        if not isinstance(deps, dict):
            continue
        for name, raw_version in deps.items():
            version = str(raw_version or "").strip()
            line = _line_for_key(source.content, str(name))
            excerpt = lines[line - 1].strip() if 1 <= line <= len(lines) else f'"{name}": "{version}"'
            if "http://" in version.lower():
                findings.append(
                    _draft(
                        agent=agent,
                        rule_id="dependency_insecure_url",
                        category="security",
                        severity="high",
                        title=f"JavaScript dependency over HTTP: {name}",
                        explanation="Dependency URL uses unencrypted HTTP.",
                        file_path=source.path,
                        line=line,
                        excerpt=excerpt,
                        suggested_fix="Use a registry package or HTTPS URL.",
                        discriminator=f"{section}:{name}",
                        extra={"package": name, "section": section},
                    )
                )
            elif version in {"*", "latest", "", "x", "X"}:
                findings.append(
                    _draft(
                        agent=agent,
                        rule_id="dependency_wildcard",
                        category="dependency",
                        severity="medium",
                        title=f"Wildcard dependency version: {name}",
                        explanation=(
                            f"Dependency '{name}' in {section} uses "
                            f"'{version or 'empty'}', allowing unreviewed upgrades."
                        ),
                        file_path=source.path,
                        line=line,
                        excerpt=excerpt,
                        suggested_fix="Pin the dependency to a reviewed semver range or exact version.",
                        discriminator=f"{section}:{name}",
                        extra={"package": name, "section": section},
                    )
                )
    return findings


def _scan_dockerfile(source: SourceFile, *, agent: str) -> list[FindingDraft]:
    findings: list[FindingDraft] = []
    for line_number, raw_line in enumerate(source.content.splitlines(), start=1):
        line = raw_line.strip()
        if not line.upper().startswith("FROM "):
            continue
        image = line.split()[1] if len(line.split()) > 1 else ""
        if not image or image.startswith("--"):
            continue
        if "@sha256:" in image:
            continue
        tag = image.rsplit(":", 1)[-1] if ":" in image else ""
        if not tag or tag == "latest":
            findings.append(
                _draft(
                    agent=agent,
                    rule_id="docker_base_unpinned",
                    category="dependency",
                    severity="low",
                    title="Docker base image is not pinned",
                    explanation=(
                        f"Base image '{image}' is unpinned or uses ':latest', "
                        "making builds non-reproducible."
                    ),
                    file_path=source.path,
                    line=line_number,
                    excerpt=line,
                    suggested_fix="Pin the base image to a specific version or digest.",
                    discriminator=image,
                    extra={"image": image},
                    confidence=0.75,
                )
            )
    return findings


def scan_dependencies(
    files: list[SourceFile],
    *,
    agent: str = "dependency_audit",
) -> list[FindingDraft]:
    findings: list[FindingDraft] = []
    for source in files:
        basename = source.path.rsplit("/", 1)[-1].lower()
        if basename.startswith("requirements") and basename.endswith(".txt"):
            findings.extend(_scan_requirements(source, agent=agent))
        elif basename == "package.json":
            findings.extend(_scan_package_json(source, agent=agent))
        elif basename == "dockerfile" or basename.startswith("dockerfile."):
            findings.extend(_scan_dockerfile(source, agent=agent))
    return findings


__all__ = ["scan_dependencies"]
