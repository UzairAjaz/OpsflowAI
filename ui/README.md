# OpsFlow AI UI

React + Vite + TypeScript + Tailwind + shadcn-style components.

## Run

Start the API first:

```powershell
.\.venv\Scripts\python.exe -m uvicorn api.main:app --port 8000
```

Then start the UI:

```powershell
cd ui
npm install
npm run dev
```

Open `http://localhost:5173`.

The UI uses `AUTH_DEV_MODE` through the API. If you use an API key, copy
`.env.example` to `.env.local` and set `VITE_API_KEY`.

## Add the Retriva-AI project

Open **Settings → Project profiles → Add project** and enter:

| Field | Value |
|---|---|
| Tenant | `retriva` |
| Project name | `retriva-api` |
| Repository URL | `https://github.com/UzairAjaz/Retriva-AI` |
| Base branch | `main` |
| Test command | `python -m pytest tests/test_usage.py` |
| Local repository path | `C:\Users\RQ\Documents\Retriva-AI` |
| CloudWatch log group | `/opsflow/retriva-api` |

The first project creates its tenant automatically. No seed data is used.

## Implemented screens

- App shell, routing, responsive navigation
- Dashboard metric cards, 7-day stacked trend, real health strip
- Incidents list with project/status/severity filters, search, occurrences, and pagination
- Incident detail with pipeline stepper, overview, timeline, patch/validation, verification, and context sidebar
- Approvals queue for remediation approvals and Draft PR reviews
- Project profile CRUD
- Global and per-project kill switches
- Empty and error states for an empty database

## Smoke test

With the API and dev server running:

```powershell
npx playwright install chromium
npm run smoke
```

Screenshots are written to `ui/.tmp/`.
