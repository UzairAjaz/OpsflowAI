from __future__ import annotations

import hashlib
import re
from typing import Any

from app.agents.runtime.contracts import FindingDraft

_WHITESPACE = re.compile(r"\s+")


def normalize_path(path: str) -> str:
    cleaned = str(path or "").strip().replace("\\", "/")
    while cleaned.startswith("./"):
        cleaned = cleaned[2:]
    cleaned = cleaned.lstrip("/")
    parts = [part for part in cleaned.split("/") if part not in {"", "."}]
    return "/".join(parts)


def normalize_evidence(text: str) -> str:
    return _WHITESPACE.sub(" ", str(text or "")).strip()


def fingerprint_for(
    *,
    agent: str,
    rule_id: str,
    file_path: str,
    evidence: str,
    discriminator: str = "",
) -> str:
    """Stable dedupe key: line moves keep the same fingerprint."""
    payload = "\x1f".join(
        [
            str(agent or "").strip().lower(),
            str(rule_id or "").strip().lower(),
            normalize_path(file_path),
            normalize_evidence(evidence)[:600],
            str(discriminator or "").strip()[:200],
        ]
    )
    return hashlib.sha256(payload.encode("utf-8", errors="replace")).hexdigest()


def fingerprint_for_draft(draft: FindingDraft) -> str:
    return fingerprint_for(
        agent=draft.agent,
        rule_id=draft.rule_id,
        file_path=draft.file_path,
        evidence=draft.evidence,
        discriminator=str(draft.evidence_data.get("discriminator") or ""),
    )


def sanitize_evidence_payload(data: dict[str, Any] | None) -> dict[str, Any]:
    """Keep only JSON-safe evidence fields; callers must pre-mask secrets."""
    cleaned: dict[str, Any] = {}
    for key, value in (data or {}).items():
        if value is None:
            continue
        if isinstance(value, (str, int, float, bool)):
            cleaned[str(key)] = value
        elif isinstance(value, (list, tuple)):
            cleaned[str(key)] = [
                item if isinstance(item, (str, int, float, bool)) else str(item)[:500]
                for item in value[:50]
            ]
        elif isinstance(value, dict):
            cleaned[str(key)] = sanitize_evidence_payload(value)
        else:
            cleaned[str(key)] = str(value)[:500]
    return cleaned


__all__ = [
    "fingerprint_for",
    "fingerprint_for_draft",
    "normalize_evidence",
    "normalize_path",
    "sanitize_evidence_payload",
]
