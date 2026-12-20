# 12 — Team Operations and Production Hardening

Phase 4 adds workspace collaboration, account recovery, audit visibility, data
lifecycle controls, and baseline production security headers.

## Team roles and invitations

| Role | Access |
|---|---|
| `owner` | Everything, including workspace deletion and owner management |
| `admin` | Projects, credentials, kill switches, invitations, roles |
| `approver` | Remediation and Draft PR decisions |
| `responder` | Acknowledge, retry, verify |
| `viewer` | Read-only |

Owners and admins can invite members from **Settings → Team**. Invitations:

- are one-time links;
- expire after `AUTH_INVITATION_TTL_HOURS`;
- are bound to the invited email;
- are stored as hashes in `invitations`;
- are tenant-scoped with RLS.

An acceptance requires the invited email and a password. A user with multiple
memberships keeps the existing `users.tenant_id` as their default workspace.

At least one owner must always remain; demoting or removing the final owner is
blocked.

Endpoints:

```text
GET    /api/v1/team/members
GET    /api/v1/team/invitations
POST   /api/v1/team/invitations
DELETE /api/v1/team/invitations/{invitation_id}
PUT    /api/v1/team/members/{user_id}
DELETE /api/v1/team/members/{user_id}
POST   /api/v1/auth/accept-invitation
```

## Password reset

- `POST /api/v1/auth/forgot-password`
- `POST /api/v1/auth/reset-password`

Reset tokens are hashed, one-time, and expire after
`AUTH_PASSWORD_RESET_TTL_MINUTES`. A successful reset revokes every refresh
session for the user. The forgot-password response is intentionally generic to
avoid account enumeration. In local development, the response may include the
reset link when SMTP is not configured.

## Email verification

- `POST /api/v1/auth/verify-email`
- `POST /api/v1/auth/resend-verification`

Verification tokens are hashed and one-time. `AUTH_REQUIRE_EMAIL_VERIFICATION`
can block login for unverified accounts. New signups are auto-verified in the
local flow; existing accounts can use the resend endpoint.

## Audit log

**Settings → Audit** and `GET /api/v1/audit` expose tenant-scoped audit events:

- ingestion and routing;
- patch validation and tests;
- Draft PR and CI state;
- merge, verification, and reverts;
- project, credential, kill-switch, and team actions;
- workspace deletion.

Audit rows include actor, action, structured details, tenant/incident scope, IP,
and timestamp. Secrets are never written to audit details.

## Workspace export and deletion

- `GET /api/v1/workspace/export` returns JSON for workspace metadata, members,
  projects/routes, incidents, and audit history. Credentials are excluded.
- `DELETE /api/v1/workspace` requires the workspace slug as confirmation.

Deletion is a **soft delete**:

- `tenants.status` becomes `deleted`;
- active memberships become `disabled`;
- refresh sessions are revoked;
- new logins are rejected.

A scheduled retention worker can hard-delete data after the agreed retention
window. Those tables and backups should be covered by the backup policy.

## Security headers

API responses include:

```text
X-Content-Type-Options: nosniff
X-Frame-Options: DENY
Referrer-Policy: no-referrer
Permissions-Policy: camera=(), microphone=(), geolocation=()
Content-Security-Policy: default-src 'none'; frame-ancestors 'none'; base-uri 'none'
Cache-Control: no-store on /api/v1/auth/*
Strict-Transport-Security in production
```

## Credential and key rotation

- Re-saving a project's AWS credential through `PUT /api/v1/projects/{id}/credentials/aws`
  validates it again and replaces the encrypted payload. The previous access key
  or role material is no longer used.
- `project_credentials.key_version` records the encryption key version.
- Master-key rotation and re-encryption are operational tasks; retain the old
  key version until all rows have been re-encrypted.

## Production checklist

- `AUTH_DEV_MODE=false`
- `AUTH_COOKIE_SECURE=true`
- strong `AUTH_JWT_SECRET`
- `SECRETS_ENCRYPTION_KEY` stored outside source control
- `INGESTION_PLATFORM_FALLBACK=false`
- explicit `API_CORS_ORIGINS`
- HTTPS termination in front of the API
- non-owner PostgreSQL role for RLS enforcement
- encrypted backups and a tested restore procedure
- secret rotation and key version retention
- email/SMTP provider configured for invitations and resets
- monitoring for 5xx, queue depth, ingestion errors, and auth failures

## Deferred operational work

- MFA/TOTP
- billing and plan enforcement
- automated retention/hard-delete worker
- one-click tenant connector
- per-tenant GitHub App installation UI beyond the installation ID field
