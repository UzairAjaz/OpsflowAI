# 06 — Environment Routing

Environment routing maps a CloudWatch log group to the Git branch where OpsFlow should open a Draft PR. It lets one project profile serve development, QA, staging, UAT, and production without duplicating repository configuration.

## Why it exists

A single `target_branch` cannot represent multiple environments. With one project per service, OpsFlow would otherwise need five duplicate profiles, five kill switches, and five test configurations. Environment routing keeps one project profile and adds an explicit route table.

Example:

| Source log group | Target branch | Environment |
|---|---|---|
| `/opsflow/api-prod` | `main` | prod |
| `/opsflow/api-staging` | `staging` | staging |
| `/opsflow/api-dev` | `dev` | dev |
| `/opsflow/api-uat` | `uat` | uat |

## Data model

Routes live in the normalized `project_environment_routes` table, not a JSON column.

| Column | Type | Purpose |
|---|---|---|
| `route_id` | UUID | Primary key |
| `mapping_id` | UUID | FK to `repository_mappings`, cascade delete |
| `tenant_id` | string | Tenant-scoped lookup |
| `environment` | string, nullable | Human-readable environment label |
| `source_log_group` | string(512) | CloudWatch log group to match |
| `target_branch` | string(255) | Branch used for the Draft PR |
| `enabled` | boolean | Disable a route without deleting it |
| `created_at`, `updated_at` | timestamps | Audit metadata |

Constraints:

- `UNIQUE (mapping_id, source_log_group)`
- index on `(tenant_id, source_log_group)`
- maximum 50 routes per project enforced by the API

The project-level `target_branch` remains the default fallback branch. `routing_fallback` controls what happens when no route matches.

## Resolution order

```mermaid
flowchart TD
  A["Incident arrives with log_group + environment"] --> B{"Exact route for tenant + log group?"}
  B -->|Yes| C["routing_source = exact_match<br/>use route.target_branch"]
  B -->|No| D{"Unambiguous environment match?"}
  D -->|Yes| E["routing_source = environment_match<br/>use route.target_branch"]
  D -->|No| F{"Project fallback policy"}
  F -->|project_branch| G["routing_source = fallback<br/>use mapping.target_branch"]
  F -->|manual_review| H["status = awaiting_routing<br/>no PR is opened"]
  F -->|analysis_only| I["analysis_only = true<br/>no PR is opened"]
  F -->|No project context| J["routing_source = unmapped<br/>analysis-only"]
```

The implementation is `app/routing/resolver.py`. When a project was already resolved by service, routes are scoped to that project. If no project is found, an exact route can still identify its project. Ambiguous environment or log-group matches fail closed rather than guessing a branch.

## Fallback policies

| Policy | Behavior | Use when |
|---|---|---|
| `project_branch` | Uses `repository_mappings.target_branch`; source is `fallback` | You have a safe default branch for unmatched groups |
| `manual_review` | Ingests the incident with status `awaiting_routing`; no PR | Unmapped errors must be explicitly routed by a human |
| `analysis_only` | Ingests and analyzes; no branch or PR | You want evidence without automated remediation |

A missing log group is never silently treated as a production branch unless the project explicitly chooses `project_branch`.

## Incident snapshot

At ingest time OpsFlow stores:

- `resolved_target_branch`
- `route_id`
- `routing_source` (`exact_match`, `environment_match`, `fallback`, `unmapped`)

The code-fix runner and revert/verification flows use the incident snapshot, not the current project configuration. Changing routing later does not retarget an in-flight PR. Legacy incidents without a snapshot fall back to the project default branch and display a notice in the UI.

## API payload

Create or update a project with nested routes:

```json
{
  "tenant_id": "retriva",
  "service": "retriva-api",
  "repo_url": "https://github.com/UzairAjaz/Retriva-AI",
  "target_branch": "main",
  "routing_fallback": "project_branch",
  "routes": [
    {
      "source_log_group": "/opsflow/api-prod",
      "target_branch": "main",
      "environment": "prod"
    },
    {
      "source_log_group": "/opsflow/api-staging",
      "target_branch": "staging",
      "environment": "staging"
    }
  ]
}
```

`PUT /api/v1/projects/{mapping_id}` performs a full replace inside one transaction: validate, upsert matching routes, delete removed routes. Omit `routes` to leave them unchanged. An empty `routes` array removes all routes.

Validation:

- `source_log_group` must be unique per project.
- `target_branch` must be a valid Git branch name.
- `routing_fallback` must be `project_branch`, `manual_review`, or `analysis_only`.
- Maximum 50 routes.

## UI setup

Open **Projects → Add/Edit project**:

1. Set the **Default target branch**.
2. In **Environment Routing**, add one row per environment.
3. Enter the source log group, target branch, and optional environment label.
4. Choose the fallback policy under **If an alert's log group isn't listed**.
5. Save. The project table shows `N routes · fallback <policy>`.

The modal blocks duplicate log groups and incomplete rows before calling the API.

## Backfill legacy projects

If a project still has the legacy `log_group` field and no routes:

```bash
python -m scripts.backfill_environment_routes --dry-run
python -m scripts.backfill_environment_routes
```

The script creates one exact-match route per non-empty legacy log group using the mapping's `target_branch`. It is idempotent.

## Related guides

- Event fields used for routing: [Log Requirements](./03-log-requirements.md)
- Configure routes: [Setup Guide](./04-setup-guide.md)
- Unmapped incidents: [Troubleshooting](./09-troubleshooting.md)
