from __future__ import annotations

import os
import re
import shlex
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

from app.config import settings
from observability.logging import get_logger

log = get_logger(stage="code_fix.test_runner")

SANDBOX_BOUNDARY_PREFIX = "sandbox boundary enforcement"

# Only non-secret, OS-essential variables are forwarded to the test process.
# Everything else from the host environment (AWS_*, GITHUB_*, DATABASE_URL,
# SMTP_*, JWT/encryption keys, proxy credentials, etc.) is intentionally dropped.
_SAFE_ENV_KEYS = (
    "PATH",
    "HOME",
    "USERPROFILE",
    "SYSTEMROOT",
    "WINDIR",
    "TEMP",
    "TMP",
    "LANG",
    "LC_ALL",
)

# Shell control/redirection operators are rejected rather than interpreted.
_FORBIDDEN_SHELL_CHARS = frozenset("|&;<>`\n\r")
_FORBIDDEN_SHELL_SEQUENCES = ("$(", "<(", ">(", "${")

_SECRET_ASSIGNMENT_RE = re.compile(
    r"(?i)((?:--?)?(?:password|passwd|secret|token|api[_-]?key|access[_-]?key|"
    r"auth[_-]?token|client[_-]?secret)(?:=|\s+))(\S+)"
)
_URL_CREDENTIALS_RE = re.compile(r"(https?://)([^/\s:@]+):([^/\s@]+)@")
_KNOWN_TOKEN_RE = re.compile(
    r"(AKIA[0-9A-Z]{16}|gh[pousr]_[A-Za-z0-9_]{20,}|sk-[A-Za-z0-9_-]{16,})"
)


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


def _mask_sensitive_command(command: str) -> str:
    """Keep commands readable in audit/log output while masking secrets."""
    masked = _URL_CREDENTIALS_RE.sub(r"\1***:***@", command)
    masked = _SECRET_ASSIGNMENT_RE.sub(r"\1***", masked)
    masked = _KNOWN_TOKEN_RE.sub("***", masked)
    return masked


def _validate_test_command(command: str) -> tuple[list[str] | None, str | None]:
    """Return a safe argv list or a sandbox-policy rejection reason."""
    if any(char in _FORBIDDEN_SHELL_CHARS for char in command) or any(
        sequence in command for sequence in _FORBIDDEN_SHELL_SEQUENCES
    ):
        return (
            None,
            "shell operators and redirection are not allowed in test commands",
        )
    try:
        args = shlex.split(command, posix=True)
    except ValueError as exc:
        return None, f"invalid test command syntax: {exc}"
    if not args:
        return None, "test command is empty"
    if any("\x00" in arg for arg in args):
        return None, "NUL bytes are not allowed in test commands"
    return args, None


def _test_env(repo_root: Path) -> dict[str, str]:
    """Build a minimal subprocess environment without host secrets."""
    env: dict[str, str] = {}
    for key in _SAFE_ENV_KEYS:
        value = os.environ.get(key)
        if value:
            env[key] = value

    env.setdefault("PATH", "")
    if "HOME" not in env:
        home = env.get("USERPROFILE", "")
        if home:
            env["HOME"] = home
        else:
            env["HOME"] = ""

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
    """Apply the patch to a disposable worktree and run a simple argv command.

    Security boundaries:
    - no shell interpretation (shell=False + shlex.split),
    - shell operators/redirection are rejected before execution,
    - only a minimal non-secret environment is forwarded,
    - the command runs only inside the disposable worktree created from the
      project's local repository root, with a hard timeout.
    """
    raw_command = (test_command or "").strip()
    if not raw_command:
        return ProjectTestResult(status="not_configured", command="")
    display_command = _mask_sensitive_command(raw_command)

    args, validation_error = _validate_test_command(raw_command)
    if validation_error or args is None:
        reason = validation_error or "invalid test command"
        log.bind(
            command=display_command,
            boundary=SANDBOX_BOUNDARY_PREFIX,
            reason=reason,
        ).warning("test command rejected by sandbox policy")
        return ProjectTestResult(
            status="error",
            command=display_command,
            error=f"{SANDBOX_BOUNDARY_PREFIX}: {reason}",
        )

    resolved_repo_root = Path(repo_root).expanduser().resolve()
    if not resolved_repo_root.is_dir():
        return ProjectTestResult(
            status="error",
            command=display_command,
            error=f"repository root not found: {resolved_repo_root}",
        )

    configured_timeout = max(1, int(settings.code_fix_test_timeout_seconds))
    if timeout_seconds is None:
        timeout = configured_timeout
    else:
        timeout = max(1, min(int(timeout_seconds), configured_timeout))

    temp_dir = Path(tempfile.mkdtemp(prefix="opsflow-tests-")).resolve()
    worktree = (temp_dir / "repo").resolve()
    patch_file = temp_dir / "patch.diff"
    patch_file.write_text(
        patch_diff.rstrip("\n") + "\n",
        encoding="utf-8",
        newline="\n",
    )

    try:
        check = _run_git(
            ["cat-file", "-e", f"{commit_sha}^{{commit}}"],
            cwd=resolved_repo_root,
        )
        if check.returncode != 0:
            _run_git(["fetch", "--quiet", "origin"], cwd=resolved_repo_root, timeout=120)
            check = _run_git(
                ["cat-file", "-e", f"{commit_sha}^{{commit}}"],
                cwd=resolved_repo_root,
            )
        if check.returncode != 0:
            return ProjectTestResult(
                status="error",
                command=display_command,
                error=f"commit is not available in the local repository: {commit_sha}",
            )

        added = _run_git(
            ["worktree", "add", "--detach", "--force", str(worktree), commit_sha],
            cwd=resolved_repo_root,
            timeout=120,
        )
        if added.returncode != 0:
            return ProjectTestResult(
                status="error",
                command=display_command,
                error=(added.stderr or added.stdout).strip()[:1000],
            )

        # Hard boundary: the test command may only run in the disposable
        # worktree created inside our own temp directory.
        if not worktree.is_dir() or temp_dir not in worktree.parents:
            log.bind(
                command=display_command,
                boundary=SANDBOX_BOUNDARY_PREFIX,
                worktree=str(worktree),
            ).error("test worktree escaped sandbox directory")
            return ProjectTestResult(
                status="error",
                command=display_command,
                error=(
                    f"{SANDBOX_BOUNDARY_PREFIX}: test worktree is outside the "
                    "disposable sandbox directory"
                ),
            )

        check_patch = _run_git(
            ["apply", "--check", str(patch_file)],
            cwd=worktree,
        )
        if check_patch.returncode != 0:
            return ProjectTestResult(
                status="error",
                command=display_command,
                error=(check_patch.stderr or check_patch.stdout).strip()[:1000],
            )

        applied = _run_git(["apply", str(patch_file)], cwd=worktree)
        if applied.returncode != 0:
            return ProjectTestResult(
                status="error",
                command=display_command,
                error=(applied.stderr or applied.stdout).strip()[:1000],
            )

        clean_env = _test_env(resolved_repo_root)
        # Resolve executables against the sanitized PATH (important on Windows
        # for npm.cmd and similar shims) without changing the parsed argv.
        resolved_executable = shutil.which(
            args[0], path=clean_env.get("PATH") or None
        )
        run_kwargs: dict = {}
        if resolved_executable:
            run_kwargs["executable"] = resolved_executable

        started = time.perf_counter()
        log.bind(
            command=display_command,
            cwd=str(worktree),
            timeout_seconds=timeout,
        ).info("executing project test command in sandbox")
        try:
            completed = subprocess.run(
                args,
                cwd=str(worktree),
                shell=False,
                capture_output=True,
                text=True,
                timeout=timeout,
                env=clean_env,
                **run_kwargs,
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
                command=display_command,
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
            error_message = (
                f"{SANDBOX_BOUNDARY_PREFIX}: test command exceeded "
                f"{timeout}s timeout and was terminated"
            )
            log.bind(
                command=display_command,
                cwd=str(worktree),
                boundary=SANDBOX_BOUNDARY_PREFIX,
                timeout_seconds=timeout,
            ).warning(
                "test command timed out; sandbox boundary enforcement terminated it"
            )
            return ProjectTestResult(
                status="timeout",
                command=display_command,
                duration_ms=duration_ms,
                output=output[: settings.code_fix_test_output_chars],
                error=error_message,
            )
        except PermissionError as exc:
            log.bind(
                command=display_command,
                cwd=str(worktree),
                boundary=SANDBOX_BOUNDARY_PREFIX,
                error=str(exc),
            ).warning("test command blocked by sandbox permission boundary")
            return ProjectTestResult(
                status="error",
                command=display_command,
                error=(
                    f"{SANDBOX_BOUNDARY_PREFIX}: permission denied executing "
                    f"test command: {exc}"
                )[:1000],
            )
        except FileNotFoundError as exc:
            log.bind(
                command=display_command,
                cwd=str(worktree),
                boundary=SANDBOX_BOUNDARY_PREFIX,
                error=str(exc),
            ).warning("test command executable not found inside sandbox")
            return ProjectTestResult(
                status="error",
                command=display_command,
                error=(
                    f"{SANDBOX_BOUNDARY_PREFIX}: executable not found: {exc}"
                )[:1000],
            )
        except OSError as exc:
            log.bind(
                command=display_command,
                cwd=str(worktree),
                boundary=SANDBOX_BOUNDARY_PREFIX,
                error=str(exc),
            ).warning("test command failed at sandbox OS boundary")
            return ProjectTestResult(
                status="error",
                command=display_command,
                error=(
                    f"{SANDBOX_BOUNDARY_PREFIX}: could not execute test "
                    f"command: {exc}"
                )[:1000],
            )
    except Exception as exc:
        return ProjectTestResult(
            status="error",
            command=display_command,
            error=str(exc)[:1000],
        )
    finally:
        _run_git(
            ["worktree", "remove", "--force", str(worktree)],
            cwd=resolved_repo_root,
        )
        shutil.rmtree(temp_dir, ignore_errors=True)


__all__ = [
    "ProjectTestResult",
    "SANDBOX_BOUNDARY_PREFIX",
    "run_project_tests",
]
