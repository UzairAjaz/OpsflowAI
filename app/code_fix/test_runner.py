from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

from app.config import settings


@dataclass
class ProjectTestResult:
    status: str
    command: str
    exit_code: int | None = None
    duration_ms: int = 0
    output: str = ""
    error: str = ""

    def as_dict(self) -> dict:
        return {
            "status": self.status,
            "command": self.command,
            "exit_code": self.exit_code,
            "duration_ms": self.duration_ms,
            "output": self.output,
            "error": self.error,
        }


def _run_git(args: list[str], *, cwd: Path, timeout: int = 60) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        timeout=timeout,
        shell=False,
    )


def _test_env(repo_root: Path) -> dict[str, str]:
    env = os.environ.copy()
    venv_bin = repo_root / (".venv/Scripts" if os.name == "nt" else ".venv/bin")
    if venv_bin.is_dir():
        env["PATH"] = str(venv_bin) + os.pathsep + env.get("PATH", "")
    env["PYTHONUNBUFFERED"] = "1"
    return env


def run_project_tests(
    *,
    repo_root: Path,
    commit_sha: str,
    patch_diff: str,
    test_command: str,
    timeout_seconds: int | None = None,
) -> ProjectTestResult:
    """Apply the patch to a worktree at the incident commit and run the tests.

    The worktree is disposable. Failures are returned as data instead of being
    raised so the caller can persist them and block PR creation.
    """
    command = (test_command or "").strip()
    if not command:
        return ProjectTestResult(status="not_configured", command="")
    if not repo_root.is_dir():
        return ProjectTestResult(
            status="error",
            command=command,
            error=f"repository root not found: {repo_root}",
        )

    timeout = timeout_seconds or settings.code_fix_test_timeout_seconds
    temp_dir = Path(tempfile.mkdtemp(prefix="opsflow-tests-"))
    worktree = temp_dir / "repo"
    patch_file = temp_dir / "patch.diff"
    patch_file.write_text(patch_diff.rstrip() + "\n", encoding="utf-8")

    try:
        check = _run_git(
            ["cat-file", "-e", f"{commit_sha}^{{commit}}"],
            cwd=repo_root,
        )
        if check.returncode != 0:
            _run_git(["fetch", "--quiet", "origin"], cwd=repo_root, timeout=120)
            check = _run_git(
                ["cat-file", "-e", f"{commit_sha}^{{commit}}"],
                cwd=repo_root,
            )
        if check.returncode != 0:
            return ProjectTestResult(
                status="error",
                command=command,
                error=f"commit is not available in the local repository: {commit_sha}",
            )

        added = _run_git(
            ["worktree", "add", "--detach", "--force", str(worktree), commit_sha],
            cwd=repo_root,
            timeout=120,
        )
        if added.returncode != 0:
            return ProjectTestResult(
                status="error",
                command=command,
                error=(added.stderr or added.stdout).strip()[:1000],
            )

        check_patch = _run_git(
            ["apply", "--check", str(patch_file)],
            cwd=worktree,
        )
        if check_patch.returncode != 0:
            return ProjectTestResult(
                status="error",
                command=command,
                error=(check_patch.stderr or check_patch.stdout).strip()[:1000],
            )

        applied = _run_git(["apply", str(patch_file)], cwd=worktree)
        if applied.returncode != 0:
            return ProjectTestResult(
                status="error",
                command=command,
                error=(applied.stderr or applied.stdout).strip()[:1000],
            )

        started = time.perf_counter()
        try:
            completed = subprocess.run(
                command,
                cwd=worktree,
                shell=True,
                capture_output=True,
                text=True,
                timeout=timeout,
                env=_test_env(repo_root),
            )
            duration_ms = int((time.perf_counter() - started) * 1000)
            output = "\n".join(
                part.strip()
                for part in (completed.stdout, completed.stderr)
                if part and part.strip()
            )
            limit = settings.code_fix_test_output_chars
            if len(output) > limit:
                output = output[:limit] + "\n...[truncated]"
            return ProjectTestResult(
                status="passed" if completed.returncode == 0 else "failed",
                command=command,
                exit_code=completed.returncode,
                duration_ms=duration_ms,
                output=output,
            )
        except subprocess.TimeoutExpired as exc:
            duration_ms = int((time.perf_counter() - started) * 1000)
            stdout = exc.stdout if isinstance(exc.stdout, str) else ""
            stderr = exc.stderr if isinstance(exc.stderr, str) else ""
            output = "\n".join(
                part.strip() for part in (stdout, stderr) if part and part.strip()
            )
            return ProjectTestResult(
                status="timeout",
                command=command,
                duration_ms=duration_ms,
                output=output[: settings.code_fix_test_output_chars],
                error=f"test command exceeded {timeout}s",
            )
    except Exception as exc:
        return ProjectTestResult(
            status="error",
            command=command,
            error=str(exc)[:1000],
        )
    finally:
        _run_git(["worktree", "remove", "--force", str(worktree)], cwd=repo_root)
        shutil.rmtree(temp_dir, ignore_errors=True)


__all__ = ["ProjectTestResult", "run_project_tests"]
