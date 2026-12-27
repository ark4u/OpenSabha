# Deploying Open Sabha on Cloud Run (free options & limits)

This note documents how to run Open Sabha (`backend/` + `frontend/` + Postgres) on Google Cloud Run without breaking the Docker Compose setup ([compose.yaml](../compose.yaml)) or the `#15` / `#18` production plan.

## What is actually free?

There are two free Cloud Run paths. Neither gives you everything `#18` asks for (Indian region, custom domain, scheduled loader, nightly off-server backups) at $0 forever, so be clear on the trade-offs:

| Option | Credit card required? | Hosting cost | Database cost | Region | Custom domain | Loader cron |
| --- | --- | --- | --- | --- | --- | --- |
| **Antigravity Apps Starter Tier** | No | **$0** (up to 10 live apps, scales to zero, 1 max instance, no startup CPU boost) | **$0** via Firebase SQL Connect (PostgreSQL developer edition; storage-capped) | Single supported region (not guaranteed to be India) | `.cloud.run` only (no `opensabha.in`) | None built in |
| **Standard Cloud Run Always-Free** | Yes (billing account for overages) | **$0** up to monthly free allowance in Tier 1 regions — **`asia-south1` (Mumbai) is Tier 1** | **Not free on Cloud SQL** (needs an external free Postgres tier such as Neon/Supabase, or paid Cloud SQL) | `asia-south1` (Mumbai) | Yes (`opensabha.in`) | Cloud Run Jobs + Cloud Scheduler (`Asia/Kolkata`) |
| **Small Indian-region VPS (`#15` / `#18`)** | Yes | Paid (~2 GB VPS) | Included (Postgres in Docker Compose) | India | Yes (`opensabha.in`) | System cron in `Asia/Kolkata` |

Verified Cloud Run Tier 1 monthly Always-Free allowances (from `cloud.google.com/run/pricing`, aggregated per billing account):
- **Request-based billing (services):** 2,000,000 requests, 180,000 vCPU-seconds, 360,000 GiB-seconds.
- **Instance-based billing / Cloud Run Jobs:** 240,000 vCPU-seconds, 450,000 GiB-seconds.

Starter Tier eligibility requires a personal **Google AI Pro** or **Google AI Ultra** account with no active or prior paid Cloud Billing account and a supported territory (`docs.cloud.google.com/docs/starter-tier#eligibility`).

## Repo prep already done

- [backend/Dockerfile](../backend/Dockerfile) runs `python -m doge.migrate` and binds `0.0.0.0:${PORT:-8000}` (`8000` in Compose, `8080` when injected by Cloud Run).
- [frontend/Dockerfile](../frontend/Dockerfile) binds `HOSTNAME=0.0.0.0` and `PORT=${PORT:-3000}` (`3000` in Compose, `8080` when injected by Cloud Run).
- `frontend/src/lib/api.ts` already calls `await connection()`, so Next.js renders pages at request time and does not require `API_URL` during `npm run build`.
- [backend/.gcloudignore](../backend/.gcloudignore) and [frontend/.gcloudignore](../frontend/.gcloudignore) exclude local caches, tests, `.venv/`, and `.env*` files while keeping built output folders needed for Starter Tier direct uploads (`--no-build`).

## Services & environment variables

Deploy two services, never commit secrets to the public repo:

### 1. API (`backend/`)
- `DATABASE_URL` (required, secret): SQLAlchemy psycopg3 URL — use the **`postgresql+psycopg://`** scheme (not `postgres://`).
- `DOGE_FIXED_NOW` (leave unset in production; test clock only).
- Startup runs `python -m doge.migrate` before starting `uvicorn doge.main:app`.
- Health endpoint: `GET /health`.

### 2. Web (`frontend/`)
- `API_URL` (required): HTTPS URL of the deployed API service (no trailing slash), e.g. `https://opensabha-api.cloud.run`.
- `SITE_URL` (required): Public HTTPS URL of the web service itself, e.g. `https://opensabha.cloud.run`, used by `ReportErrorLink` (`https://github.com/ark4u/OpenSabha/issues/new`).

### 3. Loader (`python -m doge.loader`)
The loader runs from the **same `backend/` image** and reads `DATABASE_URL`:
- Full daily refresh (`05:30 IST`): `python -m doge.loader`
- Every 15 minutes on Sitting days: `python -m doge.loader --sitting-days-only papers`

See [loader-schedule.md](loader-schedule.md) for the exact request profile and back-fill behavior.

## Deploying via Antigravity Apps (free preview on Starter Tier)

1. Open a **Remote Agents** conversation (Web, App switched to **Remote**, Mobile, or `agy --remote-agent`).
2. When prompted, connect **Google Cloud: Antigravity Apps** with the same personal Google Account.
3. Ask Antigravity to deploy `backend/` and `frontend/` from `https://github.com/ark4u/OpenSabha`:
   - Keep PostgreSQL (Firebase SQL Connect on Starter Tier) — do **not** add Firebase Auth, Firestore, ads, trackers, or cookies (ADR 0004, ADR 0005).
   - Pick an available `.cloud.run` subdomain (e.g., `opensabha.cloud.run` or `open-sabha-preview.cloud.run`).
   - Run the loader once manually (not in a request loop) and keep `raw_response` / `photo` storage usage monitored against Starter Tier's database limit.
4. Keep the Starter Tier deployment as a **free preview** until `#15` and `#18` decide between a billed Mumbai Cloud Run + Postgres setup (or Cloud Run Jobs + Cloud Scheduler in `asia-south1` / `Asia/Kolkata`) vs. the single Indian-region VPS.

## Deploying with `gcloud` (standard billing, `asia-south1` Mumbai)

Once a billed project exists and `DATABASE_URL` is stored in Secret Manager (never passed inline in committed scripts):

```bash
PROJECT_ID="<your-gcp-project-id>"
REGION="asia-south1"

# API service
gcloud run deploy opensabha-api \
  --project "$PROJECT_ID" \
  --region "$REGION" \
  --source ./backend \
  --allow-unauthenticated \
  --set-secrets "DATABASE_URL=opensabha-database-url:latest"

API_URL="$(gcloud run services describe opensabha-api --project "$PROJECT_ID" --region "$REGION" --format='value(status.url)')"

# Web service (update SITE_URL after first deploy if using a custom domain)
gcloud run deploy opensabha-web \
  --project "$PROJECT_ID" \
  --region "$REGION" \
  --source ./frontend \
  --allow-unauthenticated \
  --set-env-vars "API_URL=${API_URL},SITE_URL=https://opensabha.in"
```

After deploying, configure a Cloud Run Job using the `opensabha-api` image and two Cloud Scheduler triggers in `Asia/Kolkata` matching [loader-schedule.md](loader-schedule.md).
