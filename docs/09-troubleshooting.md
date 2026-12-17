# 09 — Troubleshooting

Start with the incident's `fix_status`, `fix_error`, and `validation_result`, then check the consumer and API logs. Most failures stop before a PR is created.

## 404 on a live trigger

A 404 usually means the request never reached the intended route, or the target app intentionally hides a test endpoint.

Check from the target instance:

```bash
curl -i http://127.0.0.1:3000/healthz
curl -i "http://127.0.0.1:3000/api/usage/projected-cost?months=0"
```

If those succeed locally but fail from your machine:

- confirm the target container is running and the host port is published;
- confirm the security group allows the port from your current public IP, not an old IP;
- prefer an SSH tunnel or a temporary narrow ingress rule over opening the port broadly.

`/debug/boom` returns 404 unless `ENABLE_TEST_BUG=true`:

```bash
ssh -i <key.pem> ubuntu@<target-host> \
  "curl -i http://127.0.0.1:3000/debug/boom"
```

The target app is Retriva (`api_server.py`). OpsFlow's own API is `api/main.py`; do not confuse the two ports.

## PR not created

Inspect the incident detail and the API/consumer logs.

Common `fix_status` values:

| Status | Check |
|---|---|
| `repo_mapping_missing` | Project profile exists and `repository_mapping_id` is set |
| `repo_root_missing` | `local_repo_root` exists on the machine running the fix |
| `commit_sha_missing` | The alert included a deployed commit SHA |
| `routing_unresolved` | The project fallback is `manual_review` or the route is unmapped |
| `target_branch_missing` | Route/project branch is non-empty and exists in GitHub |
| `disabled` | Environment/global/project code-fix switches are all enabled |
| `patch_invalid` | Read the Validation section and `fix_error` |
| `tests_failed` | Read the captured test output in the Patch tab |
| `fix_failed` | Check Ollama and GitHub App logs for the exception |
| `ci_failed` | GitHub Actions failed; a revert PR may have been opened |

Useful checks:

```bash
curl http://localhost:11434/api/tags
ollama pull qwen2.5-coder:3b

python -m app.code_fix.runner <incident_uuid>
```

Confirm `GITHUB_APP_ID`, `GITHUB_INSTALLATION_ID`, and `GITHUB_APP_PRIVATE_KEY_PATH`, and that the App is installed on the repository with Contents, Pull requests, Checks, and Metadata access. Verify the route target branch exists in GitHub.

## Tests failing in the worktree

The test command is configured per project and runs in a disposable git worktree at the incident commit (`app/code_fix/test_runner.py`).

- Run the exact command manually in a clone at the same commit.
- Use a non-interactive command, for example `python -m pytest`, not a shell session.
- Ensure dependencies are installed in the repository's `.venv` or environment used by the runner.
- Check `CODE_FIX_TEST_TIMEOUT_SECONDS` (default 300) and the captured output.
- Missing tests do not fail the run if no command is configured; the status becomes `not_configured`.

A test failure is a valid safety outcome; OpsFlow will not open a PR for a patch that breaks the project suite.

## Incident stuck in Analyzing

"Analyzing" in the UI maps to the `analyzed` stage. If no patch or PR appears:

1. Check the consumer is running exactly once.
2. Check the queue depth:

   ```bash
   aws sqs get-queue-attributes \
     --queue-url "$SQS_ALERT_QUEUE_URL" \
     --attribute-names ApproximateNumberOfMessages ApproximateNumberOfMessagesNotVisible \
     --profile "$AWS_PROFILE" --region "$AWS_REGION"
   ```

3. Check `worker/consumers/base.py` logs for handler failures and visibility heartbeats.
4. The queue visibility timeout is 900 seconds and the heartbeat is 120 seconds. A killed consumer can hold a message until visibility expires.
5. After 5 receives, the message moves to the DLQ. Inspect the DLQ and redrive only after fixing the cause.
6. Run one poll to isolate the SQS path:

   ```bash
   python -m worker.consumers.alert_consumer --once
   ```

If the incident is `analysis_only`, no PR will be created by design.

## Routing shows unmapped

- Open **Projects → Edit** and verify the **Environment Routing** rows.
- `source_log_group` must match the CloudWatch log group exactly; names are case-sensitive.
- If the alert carries an environment, an unambiguous environment route can match.
- Check the project fallback policy:
  - `project_branch` produces `routing_source=fallback`.
  - `manual_review` produces `awaiting_routing` and no PR.
  - `analysis_only` produces analysis-only and no PR.
- For legacy projects, run:

  ```bash
  python -m scripts.backfill_environment_routes --dry-run
  python -m scripts.backfill_environment_routes
  ```

The routing decision is snapshotted on the incident; editing routes does not change an existing incident. Re-triggering the exact same alert dedupes to the existing incident, so use a new error signature or commit when validating a new route.

## UI cannot reach the API

- Confirm the API process and port: `python -m uvicorn api.main:app --host 127.0.0.1 --port 8000`.
- Confirm `VITE_API_BASE_URL` points at the API.
- Add the UI origin to `API_CORS_ORIGINS` if it is not `http://localhost:5173`.
- Check the browser console and the API request log. A CORS error is not a 404.

## Database or migration errors

```bash
python -m alembic current
python -m alembic upgrade head
docker compose ps
```

Do not run destructive migrations on a database you have not backed up. The environment-routing migration should be applied before starting the API.

## Related guides

- Understand states and actions: [Usage Guide](./05-usage-guide.md)
- Configure routing: [Environment Routing](./06-environment-routing.md)
- Required alert fields: [Log Requirements](./03-log-requirements.md)
