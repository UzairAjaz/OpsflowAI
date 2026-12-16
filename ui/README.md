# OpsFlow AI UI

React + Vite + TypeScript + Tailwind + shadcn-style components.

The UI is a dark-first “mission control” console with an opt-in light theme,
command palette (`Ctrl+K` / `⌘K`), incident preview drawer, authentication,
and a dedicated incident workspace.

## Run

Start the API first:

```powershell
.\.venv\Scripts\python.exe -m uvicorn api.main:app --host 127.0.0.1 --port 8000
```

Then start the UI:

```powershell
cd ui
npm install
npm run dev
```

Open `http://127.0.0.1:5173`.

In development Vite proxies `/api` to `http://127.0.0.1:8000`, so the HttpOnly
refresh cookie stays same-origin. For a separate production API host, set
`VITE_API_BASE_URL` in `.env.local`.

## Authentication

The UI requires a signed-in session:

1. Open the UI and choose **Create a workspace**.
2. Enter your name, company, email, and a password of at least 12 characters.
3. The first user becomes the workspace owner.

Existing single-tenant deployments created users without password hashes. Set
a password once with:

```powershell
.\.venv\Scripts\python.exe -m scripts.set_password --email admin@example.com
```

Sessions use a short-lived access token held in memory plus a rotating HttpOnly
refresh cookie. The browser is redirected to `/login` when the session expires.

## Add the Retriva-AI project

Open **Projects → Add project** and enter:

| Field | Value |
|---|---|
| Project name | `retriva-api` |
| Repository URL | `https://github.com/UzairAjaz/Retriva-AI` |
| Target branch | `main` |
| Test command | `python -m pytest tests/test_usage.py` |
| Local repository path | `C:\Users\RQ\Documents\Retriva-AI` |
| Source log group | `/opsflow/retriva-api` |

## Implemented screens

- Authentication: login, signup, protected routes, session refresh, sign out
- App shell with collapsible sidebar, live status bar, command palette, and
  dark/light themes
- Mission-control dashboard with status banner, KPI cards, incident volume,
  action queue, recent incidents, remediation flow, and health matrix
- Incidents inbox with saved views, shareable URL filters, live count, stage
  rails, and a preview drawer
- Incident workspace with pipeline stepper, routing snapshot, AI disclosure,
  overview, validation evidence, split/unified diff, timeline, and verification
- Approvals inbox for remediation decisions and Draft PR reviews
- First-run setup wizard with project basics, AWS connection validation,
  environment routing, and encrypted credential save
- Help & setup page with AWS IAM policies, GitHub App instructions, pipeline,
  security, and troubleshooting
- Projects page with repository cards, environment route summaries, ingestion
  status, per-project GitHub installation ID, and project profile CRUD
- Settings with tenant-scoped kill switches, integration health, team
  invitations and roles, workspace export/danger zone, runtime details, and
  safety model
- Audit log page with tenant-scoped security and remediation history
- Password reset, email verification, and invitation acceptance screens

## Smoke test

With the API and dev server running:

```powershell
npx playwright install chromium
npm run smoke
```

By default the smoke test creates a temporary workspace. To use an existing
account instead:

```powershell
$env:SMOKE_EMAIL="you@company.com"
$env:SMOKE_PASSWORD="your-password"
npm run smoke
```

Screenshots are written to `ui/.tmp/`.
