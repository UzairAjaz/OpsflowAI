# 08 — Security Model

OpsFlow is designed around least privilege, local data processing, and explicit human approval.

## Local AI and data privacy

- Code context and error evidence are sent to `OLLAMA_BASE_URL` (default `http://localhost:11434`).
- With local Ollama, source code does not leave the machine for inference.
- If `OLLAMA_BASE_URL` points to a remote host, prompts and code snippets leave the local environment. Treat that as a data-processing change and review it with security.
- Embeddings use `EMBEDDING_BACKEND=ollama` and `nomic-embed-text` by default.
- GitHub receives only the generated patch, commit, and PR metadata, not the entire repository.

## GitHub App instead of a PAT

`integrations/github_app.py` authenticates as a GitHub App:

1. Signs a short-lived RS256 JWT from the App private key.
2. Exchanges it for an installation access token.
3. Caches the installation token for roughly 55 minutes.
4. Retries once with a fresh token on `401`/`403`.

Required repository permissions:

| Permission | Access | Reason |
|---|---|---|
| Contents | Read and write | Read source, create blobs/trees/commits/branches |
| Pull requests | Read and write | Open Draft PRs, read merge state, update the PR body |
| Checks | Read | Poll `test` and `lint` check runs |
| Metadata | Read | Required by GitHub |

No personal access token is required or recommended. The App is installed only on the target repository. OpsFlow opens Draft PRs and never merges them.

## Secrets management

The current zero-cost deployment uses:

- a local `.env` for runtime configuration;
- a local GitHub App private key (`GITHUB_APP_PRIVATE_KEY_PATH`);
- the local AWS profile/credential chain (`AWS_PROFILE`);
- PostgreSQL credentials from Docker Compose or `DATABASE_URL`.

Customer AWS credentials are stored in `project_credentials` and encrypted with
AES-256-GCM using `SECRETS_ENCRYPTION_KEY`. Secret payloads are write-only and
never returned by the API; responses expose only metadata such as the account,
role ARN, region, log groups, and last four characters of an access key. Prefer
IAM role assumption with a generated ExternalId over long-lived access keys.

AWS Secrets Manager is intentionally not part of the zero-cost stack and is not integrated into the current code. For a production rollout:

- move `DATABASE_URL`, `GITHUB_APP_PRIVATE_KEY`, `WEBHOOK_SECRET`, `AUTH_JWT_SECRET`, and provider keys to AWS Secrets Manager or SSM Parameter Store;
- grant the runtime identity read access only to the specific secret ARNs;
- rotate the GitHub App key, webhook secret, and API keys on a defined schedule;
- never commit `.env`, private keys, or AWS credentials. Restrict key file permissions.

## API and webhook authentication

- Users sign up and log in through `/api/v1/auth/*`; passwords are hashed with Argon2id.
- Access tokens are short-lived JWTs. Refresh tokens are opaque, hashed in `refresh_tokens`, rotated on every refresh, and delivered in an HttpOnly cookie.
- `GET /api/v1/auth/me` is protected by the auth guard; all business routes derive tenant scope from the access token.
- Tenant-owned tables have PostgreSQL RLS enabled and forced in addition to application-level scoping. The `opsflow_app_user` non-owner role is created by migration; production must connect with a non-owner database role.
- `POST /api/v1/webhooks/alert` validates an HMAC-SHA256 signature using `WEBHOOK_SECRET` and the `X-Signature` header (`api/security.py`).
- `TENANT_API_KEYS` can scope machine/API access by tenant and role.
- `AUTH_DEV_MODE=true` is for local development only. The config validator rejects dev auth in production; set `AUTH_DEV_MODE=false`.
- Replace `AUTH_JWT_SECRET`, `APPROVAL_TOKEN_SECRET`, and `WEBHOOK_SECRET` with strong unique values.

See [Authentication & Tenancy](./10-auth-and-tenancy.md) for the full model.

## Audit logs

Every material action is written to the `audit_logs` table:

- project creation/update and routing changes;
- kill-switch updates;
- incident acknowledgements and approvals/rejections;
- patch validation and test failures;
- Draft PR creation, CI state, merge, verification, and revert.

Incident detail renders the audit trail as a timeline. Audit rows include tenant, incident, actor, action, structured details, and timestamp.

## Tracing data handling

Distributed tracing spans contain operational metadata only: span names,
service/environment/version resource attributes, tenant/incident IDs, route or
branch names, model identifiers, attempt counts, status codes, durations, and
GitHub/Docker request metadata. Authorization headers, GitHub tokens, AWS
credentials, SMTP secrets, and raw payloads are never added to span attributes.
When `OTEL_EXPORTER=otlp` is enabled, send spans only to a trusted OpenTelemetry
Collector endpoint over HTTPS in production.

## Kill switches

Code fixing is gated by three controls:

```text
CODE_FIX_ENABLED (environment)
  AND code_fix.global_enabled (database/UI)
  AND repository_mappings.code_fix_enabled (per project)
```

`CODE_FIX_ANALYSIS_ONLY=true` or the UI analysis-only setting allows analysis but blocks branches and PRs. Environment changes require an API restart; global and project switches are applied immediately.

## Execution boundaries

- Patch validation rejects path escapes, denied prefixes, oversized diffs, and secret-like content.
- Project tests run in a disposable `git worktree`, reducing contamination of the working clone.
- The Docker sandbox (`integrations/sandbox.py`) uses memory/CPU limits and `--network none` by default.
- The target service should expose only the ports it needs; restrict security-group ingress to the current operator IP or an SSH tunnel.

## Related guides

- Required log fields and PII considerations: [Log Requirements](./03-log-requirements.md)
- Sensitive path policy: [Edge Cases](./07-edge-cases.md)
- Kill-switch operations: [Usage Guide](./05-usage-guide.md)
