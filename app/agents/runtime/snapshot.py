from __future__ import annotations

import fnmatch
import hashlib
import subprocess
from pathlib import Path
from typing import Any

from app.agents.runtime.contracts import RepoSnapshot, SourceFile
from app.agents.runtime.fingerprints import normalize_path
from app.config import settings
from observability.logging import get_logger

log = get_logger(stage="agents.snapshot")


class SnapshotError(RuntimeError):
    pass


SKIP_DIR_NAMES = {
    ".git",
    ".hg",
    ".svn",
    ".venv",
    "venv",
    "env",
    "node_modules",
    "__pycache__",
    "dist",
    "build",
    ".next",
    ".nuxt",
    ".turbo",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".tox",
    ".eggs",
    "site-packages",
    "vendor",
    "third_party",
    "coverage",
    "htmlcov",
    ".idea",
    ".vscode",
}

SKIP_BASENAMES = {
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "poetry.lock",
    "uv.lock",
    "Pipfile.lock",
    "composer.lock",
    "Cargo.lock",
    "Gemfile.lock",
}

SKIP_SUFFIXES = (
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".webp",
    ".ico",
    ".pdf",
    ".zip",
    ".gz",
    ".tar",
    ".tgz",
    ".jar",
    ".whl",
    ".pyc",
    ".pyo",
    ".so",
    ".dylib",
    ".dll",
    ".exe",
    ".bin",
    ".woff",
    ".woff2",
    ".ttf",
    ".eot",
    ".mp3",
    ".mp4",
    ".mov",
    ".avi",
    ".min.js",
    ".min.css",
    ".map",
    ".snap",
)


def parse_excluded_paths(raw: list[str] | tuple[str, ...] | str | None) -> list[str]:
    if not raw:
        return []
    if isinstance(raw, str):
        items = raw.replace("\r", "\n").replace(",", "\n").split("\n")
    else:
        items = [str(item) for item in raw]
    cleaned: list[str] = []
    for item in items:
        value = normalize_path(item.strip())
        if value and value not in cleaned:
            cleaned.append(value)
    return cleaned


def _matches_pattern(path: str, pattern: str) -> bool:
    if not pattern:
        return False
    normalized = normalize_path(pattern)
    if not normalized:
        return False
    if any(char in normalized for char in "*?["):
        if fnmatch.fnmatch(path, normalized):
            return True
        if "/" not in normalized:
            return any(fnmatch.fnmatch(part, normalized) for part in path.split("/"))
        return fnmatch.fnmatch(path, f"{normalized}/*")
    return path == normalized or path.startswith(f"{normalized}/")


def path_is_excluded(
    path: str,
    excluded: list[str],
    *,
    repo_path: str = "",
) -> tuple[bool, str]:
    normalized = normalize_path(path)
    if not normalized:
        return True, "empty_path"
    scope = normalize_path(repo_path)
    if scope and not (normalized == scope or normalized.startswith(f"{scope}/")):
        return True, "outside_repo_path"
    parts = normalized.split("/")
    for part in parts[:-1]:
        if part in SKIP_DIR_NAMES or part.endswith(".egg-info"):
            return True, "skipped_directory"
    basename = parts[-1]
    if basename in SKIP_BASENAMES:
        return True, "lockfile"
    if any(basename.endswith(suffix) for suffix in SKIP_SUFFIXES):
        return True, "binary_or_generated"
    for pattern in excluded:
        if _matches_pattern(normalized, pattern):
            return True, "excluded_by_pattern"
    return False, ""


def _decode_text(raw: bytes) -> str | None:
    if b"\x00" in raw:
        return None
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return None


def _git(repo_root: Path, args: list[str], *, timeout: int = 60) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        ["git", *args],
        cwd=str(repo_root),
        capture_output=True,
        timeout=timeout,
        shell=False,
    )


def _local_git_snapshot(
    *,
    repo_root: Path,
    commit_sha: str,
    branch: str,
    repo_path: str,
    max_files: int,
    max_file_bytes: int,
    excluded: list[str],
) -> RepoSnapshot | None:
    if not repo_root.is_dir():
        return None
    try:
        exists = _git(repo_root, ["cat-file", "-e", f"{commit_sha}^{{commit}}"])
        if exists.returncode != 0:
            # Best-effort fetch so branch heads created remotely are available.
            try:
                _git(repo_root, ["fetch", "--quiet", "origin"], timeout=60)
            except Exception:
                pass
            exists = _git(repo_root, ["cat-file", "-e", f"{commit_sha}^{{commit}}"])
        if exists.returncode != 0:
            return None
        listing = _git(
            repo_root,
            ["ls-tree", "-r", "-l", "-z", commit_sha],
            timeout=120,
        )
        if listing.returncode != 0:
            return None
    except Exception:
        log.bind(repo_root=str(repo_root)).exception("local git snapshot failed")
        return None

    skipped_reasons: dict[str, int] = {}
    candidates: list[tuple[str, str, int]] = []

    def skip(reason: str) -> None:
        skipped_reasons[reason] = skipped_reasons.get(reason, 0) + 1

    for record in listing.stdout.split(b"\x00"):
        if not record.strip():
            continue
        try:
            header, raw_path = record.split(b"\t", 1)
            fields = header.decode("ascii", errors="replace").split()
            if len(fields) < 4:
                skip("unparseable_tree_entry")
                continue
            mode, kind, blob_sha, raw_size = fields[0], fields[1], fields[2], fields[3]
            path = raw_path.decode("utf-8", errors="strict")
        except Exception:
            skip("unparseable_tree_entry")
            continue
        if kind != "blob" or mode == "120000":
            skip("non_regular_file")
            continue
        excluded_flag, reason = path_is_excluded(
            path, excluded, repo_path=repo_path
        )
        if excluded_flag:
            skip(reason or "excluded")
            continue
        try:
            size = int(raw_size)
        except ValueError:
            size = 0
        if size > max_file_bytes:
            skip("too_large")
            continue
        candidates.append((normalize_path(path), blob_sha, size))

    candidates.sort(key=lambda item: item[0])
    selected = candidates[:max_files]
    for _ in candidates[max_files:]:
        skip("max_files")

    files: list[SourceFile] = []
    for path, blob_sha, size in selected:
        try:
            shown = _git(repo_root, ["cat-file", "-p", f"{commit_sha}:{path}"], timeout=60)
        except Exception:
            skip("read_error")
            continue
        if shown.returncode != 0:
            skip("read_error")
            continue
        content = _decode_text(shown.stdout)
        if content is None:
            skip("binary_or_non_utf8")
            continue
        files.append(
            SourceFile(
                path=path,
                content=content,
                blob_sha=blob_sha,
                size=size or len(shown.stdout),
            )
        )

    return RepoSnapshot(
        branch=branch,
        commit_sha=commit_sha,
        files=files,
        skipped=sum(skipped_reasons.values()),
        skipped_reasons=skipped_reasons,
        source="local_git",
    )


def _github_snapshot(
    client: Any,
    *,
    commit_sha: str,
    branch: str,
    repo_path: str,
    max_files: int,
    max_file_bytes: int,
    excluded: list[str],
) -> RepoSnapshot:
    tree = client.get_tree(commit_sha, recursive=True)
    entries = tree.get("tree") if isinstance(tree, dict) else tree
    if not isinstance(entries, list):
        raise SnapshotError("GitHub tree response did not include tree entries")
    truncated = bool(tree.get("truncated")) if isinstance(tree, dict) else False

    skipped_reasons: dict[str, int] = {}
    candidates: list[tuple[str, str, int]] = []

    def skip(reason: str) -> None:
        skipped_reasons[reason] = skipped_reasons.get(reason, 0) + 1

    for item in entries:
        if not isinstance(item, dict):
            skip("unparseable_tree_entry")
            continue
        if item.get("type") != "blob":
            skip("non_regular_file")
            continue
        mode = str(item.get("mode") or "")
        if mode == "120000":
            skip("symlink")
            continue
        raw_path = str(item.get("path") or "")
        excluded_flag, reason = path_is_excluded(
            raw_path, excluded, repo_path=repo_path
        )
        if excluded_flag:
            skip(reason or "excluded")
            continue
        size = item.get("size")
        try:
            size_int = int(size) if size is not None else 0
        except (TypeError, ValueError):
            size_int = 0
        if size_int and size_int > max_file_bytes:
            skip("too_large")
            continue
        path = normalize_path(raw_path)
        blob_sha = str(item.get("sha") or "") or hashlib.sha256(
            path.encode("utf-8")
        ).hexdigest()
        candidates.append((path, blob_sha, size_int))

    candidates.sort(key=lambda item: item[0])
    selected = candidates[:max_files]
    for _ in candidates[max_files:]:
        skip("max_files")

    files: list[SourceFile] = []
    get_blob = getattr(client, "get_blob", None)
    for path, blob_sha, size in selected:
        try:
            if callable(get_blob) and not blob_sha.startswith("missing-"):
                content, resolved_sha = get_blob(blob_sha)
            else:
                content, resolved_sha = client.get_file_at_sha(path, commit_sha)
        except Exception:
            skip("read_error")
            continue
        if not isinstance(content, str):
            skip("binary_or_non_utf8")
            continue
        if len(content.encode("utf-8", errors="replace")) > max_file_bytes:
            skip("too_large")
            continue
        files.append(
            SourceFile(
                path=path,
                content=content,
                blob_sha=resolved_sha or blob_sha,
                size=size or len(content.encode("utf-8", errors="replace")),
            )
        )

    return RepoSnapshot(
        branch=branch,
        commit_sha=commit_sha,
        files=files,
        skipped=sum(skipped_reasons.values()),
        skipped_reasons=skipped_reasons,
        source="github_api",
        tree_truncated=truncated,
    )


def build_snapshot(
    client: Any,
    *,
    repo_full_name: str,
    repo_path: str = "",
    local_repo_root: str | None = None,
    branch: str = "main",
    max_files: int | None = None,
    max_file_bytes: int | None = None,
    excluded_paths: list[str] | tuple[str, ...] | str | None = None,
    prefer_local: bool = True,
) -> RepoSnapshot:
    """Resolve branch head and return a bounded, filtered repository snapshot."""
    branch_name = (branch or "").strip()
    if not branch_name:
        raise SnapshotError("target branch is required")
    try:
        commit_sha = client.get_branch_sha(branch_name)
    except Exception as exc:
        raise SnapshotError(f"could not resolve branch {branch_name!r}: {exc}") from exc
    if not commit_sha:
        raise SnapshotError(f"branch {branch_name!r} resolved to an empty commit SHA")

    resolved_max_files = max(1, int(max_files or settings.health_max_files))
    resolved_max_bytes = max(1024, int(max_file_bytes or settings.health_max_file_bytes))
    excluded = parse_excluded_paths(excluded_paths)

    if prefer_local and local_repo_root:
        local = _local_git_snapshot(
            repo_root=Path(local_repo_root).expanduser(),
            commit_sha=str(commit_sha),
            branch=branch_name,
            repo_path=repo_path,
            max_files=resolved_max_files,
            max_file_bytes=resolved_max_bytes,
            excluded=excluded,
        )
        if local is not None:
            return local

    snapshot = _github_snapshot(
        client,
        commit_sha=str(commit_sha),
        branch=branch_name,
        repo_path=repo_path,
        max_files=resolved_max_files,
        max_file_bytes=resolved_max_bytes,
        excluded=excluded,
    )
    if snapshot.tree_truncated:
        log.bind(
            repo=repo_full_name,
            commit_sha=commit_sha,
        ).warning("GitHub tree response was truncated; scan may be partial")
    return snapshot


__all__ = [
    "SnapshotError",
    "build_snapshot",
    "parse_excluded_paths",
    "path_is_excluded",
]
