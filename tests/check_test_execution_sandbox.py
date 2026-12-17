from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

from app.code_fix.test_runner import (
    SANDBOX_BOUNDARY_PREFIX,
    run_project_tests,
)


def _git(repo: Path, *args: str) -> str:
    completed = subprocess.run(
        ["git", *args],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
        shell=False,
    )
    return completed.stdout.strip()


def _make_repo() -> tuple[Path, str, str]:
    temp_dir = Path(tempfile.mkdtemp(prefix="opsflow-sandbox-test-"))
    repo = temp_dir / "repo"
    repo.mkdir(parents=True)
    (repo / "app").mkdir()
    (repo / "app" / "example.py").write_text("value = 1\n", encoding="utf-8")
    (repo / "env_check.py").write_text(
        "\n".join(
            [
                "import os",
                "from pathlib import Path",
                "sensitive = [",
                "    'AWS_ACCESS_KEY_ID',",
                "    'AWS_SECRET_ACCESS_KEY',",
                "    'AWS_SESSION_TOKEN',",
                "    'GITHUB_TOKEN',",
                "    'GH_TOKEN',",
                "    'DATABASE_URL',",
                "    'SMTP_PASSWORD',",
                "    'SLACK_SIGNING_SECRET',",
                "    'SECRETS_ENCRYPTION_KEY',",
                "    'AUTH_JWT_SECRET',",
                "    'OPENAI_API_KEY',",
                "]",
                "leaked = [key for key in sensitive if key in os.environ]",
                "if leaked:",
                "    print('LEAKED:' + ','.join(leaked))",
                "    raise SystemExit(2)",
                "patched = 'value = 2' in Path('app/example.py').read_text(encoding='utf-8')",
                "print('SANDBOX_ENV_OK')",
                "print('PATCH_APPLIED=' + str(patched).lower())",
                "print('CWD=' + os.getcwd())",
                "print('PATH_PRESENT=' + str(bool(os.environ.get('PATH'))).lower())",
                "print('HOME_PRESENT=' + str('HOME' in os.environ).lower())",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    (repo / "hang.py").write_text("import time\ntime.sleep(30)\n", encoding="utf-8")
    _git(repo, "init", "-q")
    _git(repo, "config", "user.email", "sandbox-test@example.com")
    _git(repo, "config", "user.name", "Sandbox Test")
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", "base")
    commit_sha = _git(repo, "rev-parse", "HEAD")
    patch_diff = (
        "--- a/app/example.py\n"
        "+++ b/app/example.py\n"
        "@@ -1 +1,2 @@\n"
        " value = 1\n"
        "+value = 2\n"
    )
    return temp_dir, commit_sha, patch_diff


def main() -> None:
    temp_dir, commit_sha, patch_diff = _make_repo()
    python_exe = Path(sys.executable).as_posix()
    repo = temp_dir / "repo"
    host_secrets = {
        "AWS_ACCESS_KEY_ID": "AKIAHOSTSECRET123456",
        "AWS_SECRET_ACCESS_KEY": "host-aws-secret-value",
        "AWS_SESSION_TOKEN": "host-aws-session-token",
        "GITHUB_TOKEN": "ghp_hostgithubtoken1234567890",
        "GH_TOKEN": "ghp_hostgithubtoken0987654321",
        "DATABASE_URL": "postgresql://opsflow:supersecret@localhost/opsflow",
        "SMTP_PASSWORD": "host-smtp-password",
        "SLACK_SIGNING_SECRET": "host-slack-signing-secret",
        "SECRETS_ENCRYPTION_KEY": "host-encryption-key",
        "AUTH_JWT_SECRET": "host-jwt-secret",
        "OPENAI_API_KEY": "sk-host-openai-key-1234567890",
    }

    try:
        real_run = subprocess.run

        with patch.dict(os.environ, host_secrets, clear=False):
            captured: list[tuple[tuple, dict]] = []

            def capture_run(*args, **kwargs):  # noqa: ANN002, ANN003
                captured.append((args, kwargs))
                return real_run(*args, **kwargs)

            with patch(
                "app.code_fix.test_runner.subprocess.run",
                side_effect=capture_run,
            ):
                result = run_project_tests(
                    repo_root=repo,
                    commit_sha=commit_sha,
                    patch_diff=patch_diff,
                    test_command=f'"{python_exe}" env_check.py',
                )

            assert result.status == "passed", result.as_dict()
            assert result.exit_code == 0, result.as_dict()
            assert "SANDBOX_ENV_OK" in result.output, result.output
            assert "PATCH_APPLIED=true" in result.output, result.output
            assert "PATH_PRESENT=true" in result.output, result.output
            assert "HOME_PRESENT=true" in result.output, result.output

            test_calls = [
                (args, kwargs)
                for args, kwargs in captured
                if args
                and isinstance(args[0], list)
                and args[0]
                and args[0][0] != "git"
            ]
            assert len(test_calls) == 1, [call[0] for call in test_calls]
            call_args, call_kwargs = test_calls[0]
            assert call_kwargs.get("shell") is False, call_kwargs
            assert isinstance(call_args[0], list), call_args
            assert call_args[0][1] == "env_check.py", call_args[0]
            passed_env = call_kwargs["env"]
            assert isinstance(passed_env, dict)
            for secret_key in host_secrets:
                assert secret_key not in passed_env, secret_key
            assert "PATH" in passed_env and passed_env["PATH"]
            assert "HOME" in passed_env
            assert passed_env.get("PYTHONUNBUFFERED") == "1"
            assert Path(call_kwargs["cwd"]).name == "repo"
            assert "opsflow-tests-" in str(call_kwargs["cwd"])
            print("happy path -> shell=False, clean env, patched worktree cwd verified")

            # Shell operators and redirection are rejected before execution.
            for bad_command in (
                f'"{python_exe}" env_check.py | tee leaked.txt',
                f'"{python_exe}" env_check.py > leaked.txt',
                f'"{python_exe}" env_check.py && echo done',
                f'"{python_exe}" env_check.py; echo done',
                f'"{python_exe}" env_check.py $(whoami)',
            ):
                with patch(
                    "app.code_fix.test_runner.subprocess.run",
                    side_effect=AssertionError("subprocess must not be called"),
                ):
                    rejected = run_project_tests(
                        repo_root=repo,
                        commit_sha=commit_sha,
                        patch_diff=patch_diff,
                        test_command=bad_command,
                    )
                assert rejected.status == "error", rejected.as_dict()
                assert rejected.error.startswith(SANDBOX_BOUNDARY_PREFIX), rejected.error
                assert "shell" in rejected.error.lower(), rejected.error
            print("shell ops -> rejected by sandbox policy before subprocess")

            # Timeout is enforced, terminated, and logged as boundary enforcement.
            log_messages: list[str] = []
            from loguru import logger

            sink_id = logger.add(
                lambda message: log_messages.append(str(message)),
                level="WARNING",
            )
            try:
                timed_out = run_project_tests(
                    repo_root=repo,
                    commit_sha=commit_sha,
                    patch_diff=patch_diff,
                    test_command=f'"{python_exe}" hang.py',
                    timeout_seconds=1,
                )
            finally:
                logger.remove(sink_id)
            assert timed_out.status == "timeout", timed_out.as_dict()
            assert timed_out.error.startswith(SANDBOX_BOUNDARY_PREFIX), timed_out.error
            assert "timeout" in timed_out.error.lower()
            assert any(
                "sandbox boundary enforcement" in message.lower()
                for message in log_messages
            ), log_messages
            print("timeout   -> command terminated and boundary enforcement logged")

            # Permission errors are reported as a sandbox boundary failure.
            permission_capture: list[dict] = []

            def permission_denied(*args, **kwargs):  # noqa: ANN002, ANN003
                if args and isinstance(args[0], list) and args[0] and args[0][0] != "git":
                    permission_capture.append(kwargs)
                    raise PermissionError("operation not permitted")
                return real_run(*args, **kwargs)

            with patch(
                "app.code_fix.test_runner.subprocess.run",
                side_effect=permission_denied,
            ):
                denied = run_project_tests(
                    repo_root=repo,
                    commit_sha=commit_sha,
                    patch_diff=patch_diff,
                    test_command=f'"{python_exe}" env_check.py',
                )
            assert denied.status == "error", denied.as_dict()
            assert denied.error.startswith(SANDBOX_BOUNDARY_PREFIX), denied.error
            assert "permission" in denied.error.lower()
            print("permission-> sandbox boundary denial logged and surfaced")

            # Sensitive-looking arguments are masked in the audited command.
            mask_capture: list[tuple[tuple, dict]] = []

            def mask_run(*args, **kwargs):  # noqa: ANN002, ANN003
                mask_capture.append((args, kwargs))
                return real_run(*args, **kwargs)

            with patch(
                "app.code_fix.test_runner.subprocess.run",
                side_effect=mask_run,
            ):
                masked = run_project_tests(
                    repo_root=repo,
                    commit_sha=commit_sha,
                    patch_diff=patch_diff,
                    test_command=f'"{python_exe}" env_check.py --password supersecret123',
                )
            assert masked.status == "passed", masked.as_dict()
            assert "supersecret123" not in masked.command, masked.command
            assert "--password ***" in masked.command, masked.command
            print("audit log -> command recorded with sensitive patterns masked")

        print(
            "[ok] test execution sandbox checks passed "
            "(no shell, clean env, operator rejection, timeout, permission and masking)"
        )
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


if __name__ == "__main__":
    main()
