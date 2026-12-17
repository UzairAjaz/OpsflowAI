# 07 — Edge Cases

OpsFlow is designed to fail closed. When evidence is incomplete or a patch is unsafe, it stops before creating a branch or PR.

## Alert fatigue and duplicate incidents

Fingerprint:

```text
service | error_class | file | line
```

Dedupe key:

```text
tenant_id | service | commit_sha | error_class | file | line | message
```

- `ingestion/code_alert_schema.py` computes both when the alert omits them.
- `ingestion/code_alerts.py` stores `ProcessedAlert` rows and increments `count`/`last_seen` for repeats.
- `ALERT_DEDUPE_WINDOW_SECONDS` (default 300) controls the peer-merging window for the generic webhook path.
- Occurrence counts are shown on the incident list and detail pages.

Different commits or messages produce different dedupe keys even when the error class and location are identical.

## Bad AI patch / sandbox rejection

A patch is rejected before PR creation when `app/code_fix/validation.py` or `app/code_fix/test_runner.py` fails.

Validation checks include:

- target file must equal the incident file;
- no absolute paths or `..` path escapes;
- denied paths from `GITHUB_DENIED_PATHS`;
- diff size limit `GITHUB_MAX_DIFF_LINES` (default 200);
- secret patterns (AWS keys, private keys, password/secret/token assignments);
- `git apply --check`;
- Python compile;
- Ruff when available.

Project tests then run in a disposable `git worktree` at the incident commit (`app/code_fix/test_runner.py`). The worktree is deleted afterward.

Resulting statuses:

| Status | Meaning |
|---|---|
| `patch_invalid` | Static validation rejected the patch |
| `tests_failed` | The configured test command failed, timed out, or errored |
| `fix_failed` | Unexpected generation or GitHub failure |
| `pr_exists` | The incident already has a PR; no duplicate is opened |

No branch or PR is created for `patch_invalid` or `tests_failed`. The Patch tab shows the validation output and test output.

`integrations/sandbox.py` provides a separate command sandbox with Docker, memory/CPU limits, and networking disabled by default (`SANDBOX_NETWORK=false`). It is used for execution flows; it is not a substitute for the code-fix test runner.

## Fix resurfaces after merge

1. A human merges the Draft PR.
2. The verification worker records the merge commit and starts `VERIFICATION_WINDOW_MINUTES` (default 15).
3. It queries CloudWatch for the original fingerprint.
4. If the fingerprint reappears, the incident becomes `resurfaced`.
5. `app/revert/service.py` opens a Draft revert PR against the resolved target branch.
6. If the window expires without a match, the incident becomes `resolved`.

CI failure on the fix PR follows a similar revert path in `app/code_fix/runner.py` (`ci_failed`).

## Consumer is down

SQS buffers alerts while the consumer is unavailable:

- alerts queue retention: 4 days;
- DLQ retention: 14 days;
- visibility timeout: 900 seconds;
- heartbeat: 120 seconds;
- redrive after 5 receives.

Start exactly one consumer:

```bash
python -m worker.consumers.alert_consumer
```

If a handler fails, `worker/consumers/base.py` leaves the message for retry instead of deleting it. A message that repeatedly fails lands in the DLQ. Check the dashboard's DLQ depth and inspect the DLQ with the AWS CLI.

## Sensitive files

The default denylist is:

```dotenv
GITHUB_DENIED_PATHS=.github/workflows/,migrations/,alembic/,auth/,payments/
```

Add sensitive files explicitly in production:

```dotenv
GITHUB_DENIED_PATHS=.github/workflows/,migrations/,alembic/,auth/,payments/,.env,Dockerfile,docker-compose.yml,secrets/
```

Validation denies any patch whose path starts with a listed prefix. The secret scan independently rejects private keys, AWS access keys, and common password/token assignments.

Also protect the repository with branch protection and CODEOWNERS. OpsFlow only creates Draft PRs; it does not bypass GitHub review policy.

## Incomplete evidence

If `commit_sha`, `file`, or `line` is missing from the alert, the Lambda marks the event `analysis_only=true`. The incident is ingested and analyzed, but no code is fetched, no patch is generated, and no PR is opened.

If the commit no longer exists in the local repository, the test runner returns an error and blocks PR creation. Fetch the target repository or verify the deployed SHA.

## Duplicate PR attempts

Before generating a patch, `app/code_fix/runner.py` skips incidents that are terminal or already have `pr_number`. Re-triggering the same endpoint therefore dedupes to the existing incident and does not create a second PR.

## Ambiguous or unmapped routes

- Two routes with the same environment are ambiguous; OpsFlow falls through to the project fallback.
- A route can be disabled without deleting it.
- Unmapped incidents remain analysis-only unless the project fallback is `project_branch`.
- See [Environment Routing](./06-environment-routing.md) and [Troubleshooting](./09-troubleshooting.md).
