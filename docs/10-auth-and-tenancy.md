# 10 — Authentication and Multi-Tenancy

Phase 1 introduces authenticated SaaS workspaces while keeping the existing
Mission Control UI and incident pipeline intact.

## Workspace model

A **tenant is a company workspace**. Users belong to workspaces through
`memberships`:

| Table | Purpose |
|---|---|
| `tenants` | Workspace identity, unique slug, plan, status |
| `users` | Global account, normalized email, Argon2id password hash |
| `memberships` | User ↔ workspace link with role and status |
| `refresh_tokens` | Hashed refresh sessions with rotation and revocation |
| `tenant_settings` | Per-workspace kill switches and settings |

Roles:

```text
owner > admin > approver > responder > viewer
```

The owner role can perform every action. A platform administrator is a separate
`users.is_platform_admin` flag and is not a tenant role.

## Session flow

1. `POST /api/v1/auth/signup` creates the user, workspace, owner membership, and
   first refresh session in one transaction.
2. `POST /api/v1/auth/login` verifies the password and issues:
   - a short-lived JWT access token returned in the JSON response;
   - a rotating opaque refresh token in an HttpOnly cookie.
3. `POST /api/v1/auth/refresh` rotates the refresh session and returns a new
   access token.
4. `POST /api/v1/auth/logout` revokes the session and clears the cookie.
5. `GET /api/v1/auth/me` returns the current user, active workspace, and
   memberships.

The UI keeps the access token in memory and restores the session on reload via
the refresh cookie. It never stores the access token in `localStorage`.

## Tenant isolation

- Every tenant-owned table carries `tenant_id`.
- API services derive scope from the authenticated principal, never from a
  request body.
- PostgreSQL RLS is enabled and forced on 18 tenant-scoped tables:
  `approval_token_uses`, `audit_logs`, `execution_logs`, `fix_outcomes`,
  `incidents`, `ingestion_cursors`, `invitations`, `memberships`,
  `processed_alerts`, `project_credentials`, `project_environment_routes`,
  `refresh_tokens`, `repository_mappings`, `rulebook_chunks`, `rulebooks`,
  `tenant_settings`, `tenants`, and `users`.
- The strict `tenant_isolation` policy supports `app.current_tenant_id`, the
  legacy `app.tenant_id`, and explicit `app.is_platform_admin`. Every
  transaction sets all three values; missing context fails closed.
- The migration creates the non-owner `opsflow_app_user` role (`NOSUPERUSER
  NOCREATEDB NOCREATEROLE NOBYPASSRLS`) with required grants. Local
  API/tests still connect as the owner `opsflow` role (which bypasses forced
  RLS); production must set `DATABASE_URL` to `opsflow_app_user` and rotate
  the local credential.
- `tests/check_auth_tenancy.py` verifies cross-tenant project, incident, approval,
  and settings isolation. `tests/check_rls_enforcement.py` verifies forced RLS,
  role privileges, and fail-closed behavior.

## Tenant-scoped settings

The former global `system_settings` kill switch has been migrated to
`tenant_settings`. Every workspace has its own:

```text
code_fix.global_enabled
code_fix.analysis_only
```

The environment-level `CODE_FIX_ENABLED` remains a deployment-wide master
switch.

## Existing users

Legacy users were created before password support. Set a password once:

```powershell
.\.venv\Scripts\python.exe -m scripts.set_password --email admin@example.com
```

New users should sign up through the UI.

## Environment

```dotenv
AUTH_DEV_MODE=false
AUTH_JWT_SECRET=change-me
AUTH_TOKEN_TTL_MINUTES=30
AUTH_REFRESH_TOKEN_TTL_DAYS=30
AUTH_COOKIE_NAME=opsflow_refresh
AUTH_COOKIE_SECURE=false
AUTH_COOKIE_SAMESITE=lax
AUTH_COOKIE_DOMAIN=
AUTH_PASSWORD_MIN_LENGTH=12
AUTH_LOGIN_RATE_LIMIT_PER_MINUTE=10
AUTH_MAX_FAILED_ATTEMPTS=5
AUTH_LOCKOUT_MINUTES=15

# Project credentials
SECRETS_ENCRYPTION_KEY=
SECRETS_KEY_VERSION=v1
OPSFLOW_AWS_ACCOUNT_ID=
AWS_VALIDATION_TIMEOUT_SECONDS=15
```

Generate the master key with:

```bash
python -c "import base64, os; print(base64.b64encode(os.urandom(32)).decode())"
```

Production requires `AUTH_DEV_MODE=false`, `AUTH_COOKIE_SECURE=true`, and a
strong `AUTH_JWT_SECRET`.

## Development proxy

Vite proxies `/api` to `http://127.0.0.1:8000`, so the refresh cookie is
same-origin in local development. Open the UI at `http://127.0.0.1:5173`.

For a production build on a separate API host, set `VITE_API_BASE_URL` and add
the UI origin to `API_CORS_ORIGINS`.

## Phase 2 — onboarding, credentials, and Help

The protected `/onboarding` route is the first-run setup wizard:

1. Project basics.
2. AWS connection (IAM role + ExternalId preferred, access-key fallback).
3. CloudWatch log groups mapped to environments and branches.
4. Review, create, validate, and save.

Credentials are stored in `project_credentials` and encrypted with
AES-256-GCM. The payload includes the role/access-key details; the metadata
contains only display-safe fields such as the AWS account, role ARN, region,
log groups, and the last four characters of an access key. The API is write-only:
secret values are never returned after saving.

The `/help` page contains AWS and GitHub setup walkthroughs, the remediation
pipeline, security model, and troubleshooting guidance.

## Completed SaaS phases

- Phase 3: per-tenant CloudWatch ingestion and remediation —
  [Ingestion Worker](./11-ingestion-worker.md).
- Phase 4: team invitations, password reset, audit log, workspace export/delete,
  and production hardening — [Team & Hardening](./12-team-and-hardening.md).

Billing, MFA, automated retention/hard-delete, and the one-click tenant
connector remain future operational work.
