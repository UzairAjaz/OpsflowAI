# 04 — Setup Guide

This guide takes a new deployment from prerequisites to the first project profile. Run API, UI, and consumer processes in separate terminals.

## Prerequisites

| Requirement | Purpose |
|---|---|
| Docker + Docker Compose | PostgreSQL (with pgvector) and Redis |
| Python 3.11+ | OpsFlow API, consumer, workers, migrations |
| Node.js 20+ | OpsFlow UI (`ui/`) |
| AWS CLI v2 + profile | CloudWatch Logs, Lambda, SQS, IAM |
| GitHub organization/repo admin | Create and install a GitHub App |
| Ollama | Local code and embedding models |
| Target repository clone | `local_repo_root` for patch validation and tests |

## Step 1 — Run locally

```bash
python -m venv .venv

# Windows PowerShell
.\.venv\Scripts\Activate.ps1
# macOS / Linux
# source .venv/bin/activate

pip install -r requirements.txt
cp .env.example .env
```

Edit `.env` before starting anything:

```dotenv
AWS_PROFILE=opsflow-prod
AWS_REGION=ap-southeast-2
SQS_ALERT_QUEUE_URL=https://sqs.<region>.amazonaws.com/<account-id>/opsflow-alerts
CODE_FIX_ENABLED=true
CODE_FIX_ANALYSIS_ONLY=false
```

Start state stores and apply migrations:

```bash
docker compose up -d postgres redis
python -m alembic upgrade head
```

Optional demo seed:

```bash
python -m scripts.seed_retriva
```

Start the three long-running processes:

```bash
# Terminal 1 — API
python -m uvicorn api.main:app --host 127.0.0.1 --port 8000

# Terminal 2 — UI
cd ui && npm install && npm run dev

# Terminal 3 — exactly one SQS consumer
python -m worker.consumers.alert_consumer
```

Verify the API and UI:

```bash
curl http://127.0.0.1:8000/health
open http://127.0.0.1:5173
```

The UI now requires authentication. Choose **Create a workspace** to create the
first owner account. Existing single-tenant users have no password hash; set one
once:

```bash
python -m scripts.set_password --email admin@example.com
```

If port 8000 is already in use, either stop the conflicting process or change `API_PORT` and `VITE_API_BASE_URL` together. Never run multiple consumers against the same queue during normal operation.

## Step 2 — AWS setup (zero-cost messaging stack)

The deployment scripts live in `deploy/aws-zero-cost/`.

```bash
cd deploy/aws-zero-cost
cp config.env.example config.env
chmod +x *.sh lib/*.sh
./00-preflight.sh
./01-sqs.sh
./02-iam.sh
./03-lambda.sh
```

The scripts create only:

- CloudWatch log group with 1-day retention;
- Lambda forwarder (`128 MB`, `30 s`);
- SQS alerts queue and DLQ;
- IAM role for the Lambda;
- CloudWatch subscription filter for `ERROR`/`CRITICAL`.

Important queue settings from `01-sqs.sh`:

| Setting | Value |
|---|---|
| Alerts queue retention | 4 days (`345600` seconds) |
| DLQ retention | 14 days (`1209600` seconds) |
| Visibility timeout | 900 seconds |
| Long polling | 20 seconds |
| Redrive | 5 receives before DLQ |

The Lambda role uses the managed `AWSLambdaBasicExecutionRole` policy plus a narrow SQS policy:

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": ["sqs:SendMessage"],
      "Resource": ["<alert-queue-arn>"]
    }
  ]
}
```

`03-lambda.sh` also grants CloudWatch Logs permission to invoke the Lambda and attaches the subscription filter. The queue URL and ARN are written to `deploy/aws-zero-cost/outputs/state.env`; copy the queue URL into `SQS_ALERT_QUEUE_URL`.

Verify the filter and queue:

```bash
aws logs describe-subscription-filters \
  --log-group-name /opsflow/retriva-api \
  --profile "$AWS_PROFILE" --region "$AWS_REGION"

aws sqs get-queue-attributes \
  --queue-url "$SQS_ALERT_QUEUE_URL" \
  --attribute-names ApproximateNumberOfMessages \
  --profile "$AWS_PROFILE" --region "$AWS_REGION"
```

## Step 3 — GitHub App setup

Create a GitHub App at **Settings → Developer settings → GitHub Apps → New GitHub App**.

Required repository permissions:

| Permission | Access | Used for |
|---|---|---|
| Contents | Read and write | Read files, create blobs/trees/commits, create branches |
| Pull requests | Read and write | Create Draft PRs, read merge state, update PR body |
| Checks | Read | Poll `test` and `lint` check runs |
| Metadata | Read | Mandatory repository metadata |

Install the App on the target repository, generate a private key, and set:

```dotenv
GITHUB_APP_ID=<app-id>
GITHUB_INSTALLATION_ID=<installation-id>
GITHUB_APP_PRIVATE_KEY_PATH=C:\path\to\app.private-key.pem
GITHUB_REPO=owner/repo
```

The client uses a short-lived JWT to obtain an installation token (`integrations/github_app.py`). Do not create a personal access token for OpsFlow.

## Step 4 — Ollama setup

```bash
ollama pull qwen2.5:3b
ollama pull qwen2.5-coder:3b
ollama pull nomic-embed-text
```

```dotenv
OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_MODEL=qwen2.5:3b
OLLAMA_CODE_MODEL=qwen2.5-coder:3b
OLLAMA_CODE_TIMEOUT_SECONDS=900
```

Verify:

```bash
curl http://localhost:11434/api/tags
```

## Step 5 — First project profile

After signup, OpsFlow opens the **Setup wizard** at `/onboarding`.

1. Enter the project name. It must match the alert `service`.
2. Enter the repository URL and default target branch.
3. Connect AWS:
   - Preferred: IAM role ARN + ExternalId. The wizard shows the trust policy,
     permission policy, and the OpsFlow AWS account to grant access to.
   - Fallback: access key + secret. The secret is encrypted at rest.
4. Add the CloudWatch log groups and test the connection.
5. Map each log group to an environment and target branch.
6. Set the test command and optional local repository path.
7. Create the project and confirm the success toast.

You can also open `/projects` and use **Add project** for later project
profiles. See [Authentication & Tenancy](./10-auth-and-tenancy.md) for the
credential model.

For existing projects that still use a single `log_group`, backfill routes:

```bash
python -m scripts.backfill_environment_routes --dry-run
python -m scripts.backfill_environment_routes
```

The backfill is idempotent and creates one exact-match route per legacy log group.

## Step 6 — Start the ingestion worker

Run the per-tenant polling worker in a separate terminal for projects using
`cloudwatch_poll`:

```bash
python -m worker.ingestion.cloudwatch_worker
```

For a single pass without starting code fixes:

```bash
python -m worker.ingestion.cloudwatch_worker --once --skip-fix
```

The worker uses the project's encrypted AWS credential. Existing
`legacy_sqs` projects continue to use the Lambda/SQS consumer. See
[Ingestion Worker](./11-ingestion-worker.md).

## Next

- Understand day-to-day use: [Usage Guide](./05-usage-guide.md)
- Configure routing: [Environment Routing](./06-environment-routing.md)
- Verify with a real error: [Log Requirements](./03-log-requirements.md)
