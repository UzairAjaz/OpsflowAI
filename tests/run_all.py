from __future__ import annotations

import subprocess
import sys
import time

TESTS = [
    "scripts.check_state",
    "scripts.check_router",
    "scripts.check_catalog",
    "scripts.check_redact",
    "scripts.check_hitl",
    "tests.check_api_health",
    "tests.check_auth_tenancy",
    "tests.check_credentials",
    "tests.check_cloudwatch_worker",
    "tests.check_team_workspace",
    "tests.check_onboarding",
    "tests.check_workspaces_audit",
    "tests.check_approval_security",
    "tests.check_test_execution_sandbox",
    "tests.check_session_revocation",
    "tests.check_rls_enforcement",
    "tests.check_webhook",
    "tests.check_ingestion",
    "tests.check_ingestion_identity",
    "tests.check_verification_security",
    "tests.check_remediation_reliability",
    "tests.check_llm_guardrails",
    "tests.check_trace_context",
    "tests.check_distributed_tracing",
    "tests.check_repository_health_scanners",
    "tests.check_repository_health",
    "tests.check_repository_health_qa",
    "tests.check_institutional_memory",
    "tests.check_profile_settings",
    "tests.check_profile_phase2",
    "tests.check_ratelimit",
    "tests.check_durable_checkpoint",
    "tests.check_worker",
    "tests.check_code_fix_kill_switch",
    "tests.check_code_alert_normalization",
    "tests.check_environment_routing",
    "tests.check_lambda_raw",
    "tests.check_ui_api",
    "tests.check_week1",
    "tests.check_kb",
    "tests.check_history",
    "tests.check_parallel_research",
    "tests.check_confidence",
    "tests.check_history_proposal",
    "tests.check_week2",
    "tests.check_sandbox",
    "tests.check_week3",
    "tests.check_approvals",
    "tests.check_notifications",
    "tests.check_week4",
    "tests.check_canary",
    "tests.check_week5",
    "tests.check_observability",
    "tests.check_learning",
    "tests.check_evals",
    "tests.check_week6",
]

def main() -> None:
    results: list[tuple[str, bool, float]] = []

    for module in TESTS:
        start = time.perf_counter()
        proc = subprocess.run(
            [sys.executable, "-m", module], capture_output=True, text=True
        )
        duration = time.perf_counter() - start
        ok = proc.returncode == 0
        results.append((module, ok, duration))
        print(f"[{'PASS' if ok else 'FAIL'}] {module} ({duration:.1f}s)")
        if not ok:
            tail = (proc.stdout + proc.stderr).strip().splitlines()[-8:]
            for line in tail:
                print("        " + line)

    passed = sum(1 for _, ok, _ in results if ok)
    total = len(results)
    print("")
    print(f"Summary: {passed}/{total} passed")
    if passed != total:
        sys.exit(1)

if __name__ == "__main__":
    main()
