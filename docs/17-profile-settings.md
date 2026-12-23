# 17 — Profile Settings

The **Profile** settings page lets signed-in users update their own display name, avatar (HTTPS URL or uploaded image), email (with verification), and password. Roles remain admin-managed.

---

## 1. What Users Can Change

- **Display name** — 1–128 characters; whitespace normalized; control characters and angle brackets rejected.
- **Avatar URL** — optional HTTPS image URL (max 512 chars), e.g. Gravatar or GitHub avatar. Empty/null clears the avatar and any uploaded photo.
- **Avatar upload** — PNG, JPEG, or WebP up to 1 MB; validated/decoded with Pillow, EXIF-orientation applied, metadata stripped, resized to 256×256 max, re-encoded as PNG. Stored locally (`uploads/avatars` by default) or S3-compatible storage; served via short-lived signed URLs. Setting an external URL or removing the photo deletes the stored upload.
- **Email change** — requires current password, sends a verification link to the new address (plus a notice to the old address), expires after `EMAIL_CHANGE_TTL_HOURS` (default 24), and only applies after verification. Verifying revokes all existing sessions/refresh tokens and bumps `token_version`; sign in again with the new email.
- **Password change** — requires current password, validates the new password policy, rejects reuse of the current password, revokes all refresh tokens, and issues a fresh session for the current browser.
- **Role / protected fields:** roles remain admin-managed via Team settings; tenant/user/platform admin flags and `token_version` are never accepted from profile requests (`422` if supplied).

Display name/avatar URL edits do not revoke sessions or bump `token_version`; `/api/v1/auth/me` returns fresh profile values.

---

## 2. Database & Migrations

- `f0a1b2c3d4e5` — adds nullable `users.avatar_url` (`String(512)`).
- `a1b2c3d4e5f6` — adds `users.avatar_storage_key`, `users.pending_email`, `users.pending_email_requested_at`.
- No new tables or RLS policies: `users` already has forced RLS and `opsflow_app_user` grants.

```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head
```

Expected head: `a1b2c3d4e5f6`.

---

## 3. API

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/v1/users/me` | Current profile: `user_id`, `tenant_id`, `email`, `display_name`, `avatar_url`, `avatar_source`, `pending_email`, `pending_email_requested_at`, `role`, `is_platform_admin`, `memberships`, `created_at` |
| `PATCH` | `/api/v1/users/me` | Update `display_name` and/or `avatar_url` (strict schema: extra fields rejected) |
| `POST` | `/api/v1/users/me/avatar` | Raw image body upload (`Content-Type: image/png|image/jpeg|image/webp`) |
| `DELETE` | `/api/v1/users/me/avatar` | Remove uploaded/external avatar |
| `GET` | `/api/v1/users/avatars/{key}?expires=&signature=` | Signed local/S3 avatar download (no auth header; HMAC/expiry checked) |
| `POST` | `/api/v1/users/me/email` | Request email change (`new_email`, `current_password`) ? pending verification |
| `DELETE` | `/api/v1/users/me/email` | Cancel pending email change |
| `POST` | `/api/v1/users/me/password` | Change password (`current_password`, `new_password`) ? rotated `AuthResponse` |
| `POST` | `/api/v1/auth/verify-email-change` | Verify email change token (`token`) |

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
- Avatar upload: PNG/JPEG/WebP only; max 1 MB (`AVATAR_MAX_UPLOAD_BYTES`), max 2048?2048 (`AVATAR_MAX_DIMENSION`), resized to `AVATAR_THUMBNAIL_SIZE` (256), re-encoded as PNG (EXIF/metadata stripped; SVG/GIF rejected).
- Email change request requires current password, validates email format/uniqueness, and rejects pending conflicts; verification link is a signed JWT (`purpose=email_change`, includes target email + tenant/user) with expiry; replay/cancel/stale links fail.
- Password change validates current password and new password policy, rejects same-as-current, bumps `token_version`, revokes all refresh tokens, and returns fresh access/refresh tokens for the current session.
- Updates/uploads are rate-limited per user (`PROFILE_UPDATE_RATE_LIMIT_PER_MINUTE`, default 30/min; `429` when exceeded).
- Audit events: `profile.updated`, `profile.avatar_uploaded`, `profile.avatar_removed`, `profile.email_change_requested`, `profile.email_change_cancelled`, `profile.email_changed`, `profile.password_changed`.

---

## 4. Avatar Strategy

- **External URL:** browser loads directly with `referrerPolicy="no-referrer"` and lazy loading; the server never fetches it. Broken URLs fall back to initials.
- **Uploaded image:** stored via local disk (default, `AVATAR_UPLOAD_DIR=uploads/avatars`) or S3-compatible storage (`AVATAR_STORAGE_BACKEND=s3`, `AVATAR_S3_BUCKET`, optional endpoint/profile/region). DB stores only the object key; profile responses return a short-lived signed URL (`AVATAR_SIGNED_URL_TTL_SECONDS`, default 1h). Local signed URLs are HMAC-protected (`/api/v1/users/avatars/{key}?expires=&signature=`); S3 uses presigned URLs. Old objects are deleted on replacement/removal/external URL save (best-effort).
- **Fallback:** shared `UserAvatar` component automatically falls back to initials for missing/broken images.

---

## 5. UI

- **Settings → Profile** tab (deep-linkable via `/settings?tab=profile`).
- **Topbar user chip** displays the shared `UserAvatar` + display name/role and navigates to Profile settings when clicked.
- Form: display name, avatar URL, upload photo (PNG/JPEG/WebP ≤1 MB), remove photo, live preview, Save/Cancel, Clear avatar URL.
- Account security card: email change (new email + current password, pending verification banner, cancel pending, local verification link), password change (current + new + confirm).
- Verification page `/verify-email-change?token=...`; on success existing sessions are signed out and the user signs in with the new email.
- After saving/uploading/removing avatars, the principal cache and auth context update reactively so the topbar name/avatar change immediately without reload.

---

## 6. Tests & Verification

- `tests/check_profile_settings.py` (registered in `tests/run_all.py`):
  - schema validation (name/avatar/forbidden fields/empty body)
  - GET/PATCH flow, persistence, audit, token continuity
  - RBAC (all roles edit own profile) + IDOR/tenant isolation
  - dev/API-key session handling and unauthenticated 401
  - per-user rate limiting
  - RLS verification of `users.avatar_url` under `opsflow_app_user`
- `tests/check_profile_phase2.py`:
  - Pillow validation/resize/EXIF strip/signature/path guards
  - avatar upload/download signed URLs, replace/remove cleanup, invalid uploads
  - email change verification flow, conflict/cancel/replay/tamper guards, session revocation
  - password change policy/current-password/session rotation/login flow
  - RLS on new profile columns under `opsflow_app_user`
- UI typecheck/build and Playwright browser QA (Profile tab, topbar navigation, preview image, save + reactive topbar update, broken-image initials fallback, clear avatar).
