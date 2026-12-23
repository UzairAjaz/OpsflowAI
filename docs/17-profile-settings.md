# 17 — Profile Settings

The **Profile** settings page lets signed-in users update their own display name and avatar. Email, workspace role, and password changes remain protected account/admin flows and are not part of this feature.

---

## 1. What Users Can Change

- **Display name** — 1–128 characters; whitespace normalized; control characters and angle brackets rejected.
- **Avatar URL** — optional HTTPS image URL (max 512 chars), e.g. Gravatar or GitHub avatar. Empty/null clears the avatar.

Everything else is read-only in the Profile tab:
- **Email** — email change requires verification and is deferred.
- **Role** — only workspace admins/owners can change roles via Team management.
- **Password** — use the existing Forgot password flow; authenticated password change is future work.
- **Tenant / platform admin flags / token version** — never accepted from profile requests (`422` if supplied).

Changes do not revoke sessions or bump `token_version`; existing access tokens remain valid and `/api/v1/auth/me` returns fresh profile values.

---

## 2. Database & Migration

- Migration `f0a1b2c3d4e5` adds nullable `users.avatar_url` (`String(512)`).
- No new tables or RLS policies: `users` already has forced RLS and `opsflow_app_user` grants.

```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head
```

Expected head: `f0a1b2c3d4e5`.

---

## 3. API

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/v1/users/me` | Current profile: `user_id`, `tenant_id`, `email`, `display_name`, `avatar_url`, `role`, `is_platform_admin`, `memberships`, `created_at` |
| `PATCH` | `/api/v1/users/me` | Update `display_name` and/or `avatar_url` (strict schema: extra fields rejected) |

`Principal` responses (`/api/v1/auth/me`, login/signup/refresh/switch-tenant) also include `avatar_url`.

### Examples

```bash
curl http://127.0.0.1:8000/api/v1/users/me \
  -H "Authorization: Bearer $OPSFLOW_TOKEN"

curl -X PATCH http://127.0.0.1:8000/api/v1/users/me \
  -H "Authorization: Bearer $OPSFLOW_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"display_name":"Ada Lovelace","avatar_url":"https://example.com/avatar.png"}'

# Clear avatar, keep name unchanged
curl -X PATCH http://127.0.0.1:8000/api/v1/users/me \
  -H "Authorization: Bearer $OPSFLOW_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"avatar_url":null}'
```

### Validation rules

- `display_name`: required if supplied; trimmed/collapsed whitespace; 1–128 chars; no control characters; no `<` or `>`.
- `avatar_url`: optional; `null`/empty clears; otherwise `https://` URL with hostname, no embedded credentials, no whitespace/control chars, max 512 chars.
- Empty body `{}` returns `422`.
- `role`, `email`, `password`, `user_id`, `tenant_id`, `is_platform_admin`, `token_version` return `422`.
- Profile endpoints require a signed-in user account. API-key/dev sessions (`user_id is None`) return `400`; unauthenticated requests return `401`.
- Updates are rate-limited per user (`PROFILE_UPDATE_RATE_LIMIT_PER_MINUTE`, default 30/min; `429` when exceeded).
- Audit event: `profile.updated` with `fields` changed (`display_name`, `avatar_url`).

---

## 4. Avatar Strategy

MVP uses **URL-based avatars + initials fallback**:
- Zero storage cost/infrastructure; works for free-tier/local deployments.
- Image is loaded directly by the browser with `referrerPolicy="no-referrer"` and `loading="lazy"`; the server never fetches the URL.
- Broken/unreachable images automatically fall back to initials via the shared `UserAvatar` component.
- File upload (S3/local storage, resizing, signed URLs) is planned for Phase 2.

---

## 5. UI

- **Settings → Profile** tab (deep-linkable via `/settings?tab=profile`).
- **Topbar user chip** displays the shared `UserAvatar` + display name/role and navigates to Profile settings when clicked.
- Form: display name, avatar URL, live preview, Save/Cancel, Clear avatar URL, read-only account details (email, role, password notes).
- After saving, the principal cache and auth context update reactively so the topbar name/avatar change immediately without reload.

---

## 6. Tests & Verification

- `tests/check_profile_settings.py` (registered in `tests/run_all.py`):
  - schema validation (name/avatar/forbidden fields/empty body)
  - GET/PATCH flow, persistence, audit, token continuity
  - RBAC (all roles edit own profile) + IDOR/tenant isolation
  - dev/API-key session handling and unauthenticated 401
  - per-user rate limiting
  - RLS verification of `users.avatar_url` under `opsflow_app_user`
- UI typecheck/build and Playwright browser QA (Profile tab, topbar navigation, preview image, save + reactive topbar update, broken-image initials fallback, clear avatar).
