from __future__ import annotations

from urllib.parse import urlparse


def normalize_repo_full_name(value: str) -> str:
    raw = (value or "").strip()
    if not raw:
        raise ValueError("repository is required")

    if raw.startswith("git@github.com:"):
        raw = raw.split(":", 1)[1]
    elif raw.startswith("http://") or raw.startswith("https://"):
        parsed = urlparse(raw)
        if parsed.hostname not in {"github.com", "www.github.com"}:
            raise ValueError("only github.com repositories are supported")
        raw = parsed.path.strip("/")

    raw = raw.removesuffix(".git").strip("/")
    parts = [part for part in raw.split("/") if part]
    if len(parts) != 2:
        raise ValueError("repository must be owner/repo or a GitHub URL")
    owner, repo = parts
    if not owner or not repo:
        raise ValueError("repository must include an owner and a name")
    return f"{owner}/{repo}"


def repo_url(full_name: str) -> str:
    return f"https://github.com/{full_name}"


__all__ = ["normalize_repo_full_name", "repo_url"]
