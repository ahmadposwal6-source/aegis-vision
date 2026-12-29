# Backend

**Latest (2026-12-08):**
- **What's built:** `core_api`, `cv_inference`, `video_ingestion`, `storage_retention_daemon`, `ai_rag_and_agent`
  and `ml_training`, up to decision **D-032**: the human-in-the-loop feedback loop, the 24-hour evidence staging
  queue, chatbot thumbs and the offline ML export (migration 0038).
- **What's still empty:** `services/alert_notification` and `services/incident_chat` (alerts and chat run in
  `core_api`), and their files in `k8s/`.
- **Where to look:** `docs/decision_log.md` and `docs/implementation_log.md`.

## Documentation

- **Overall:** `../../FYP_Documentation/` (requirements, page specifications, architecture).
- **Backend:** `docs/` (decisions, implementation log, module guides, API index, permission matrix).

## Run the tests (from `services/core_api`)

```
TEST_POSTGRES_OWNER_URL=postgresql://<owner>@127.0.0.1:<port>/postgres \
TEST_POSTGRES_APP_USER=cctv_app TEST_POSTGRES_APP_PASSWORD=<app password> \
TEST_POSTGRES_PLATFORM_USER=cctv_platform TEST_POSTGRES_PLATFORM_PASSWORD=<platform password> \
../../.venv/bin/python -B -m pytest -p no:cacheprovider -q
```

- Integration tests need a PostgreSQL server whose owner role may create databases. The roles are
  made by `docker/postgres/init/02-create-roles.sh`.
- Without `TEST_POSTGRES_OWNER_URL`, the database tests are skipped.
- **Migrations:** `alembic upgrade head`, with `MIGRATION_DATABASE_URL`, `APP_DB_USER` and
  `PLATFORM_DB_USER` set.
- **Configuration:** `.env.example`. Put real secrets only in your own `.env`.

## Run on Kubernetes (Docker Desktop)

1. In Docker Desktop, open **Settings > Kubernetes** and turn on **Enable Kubernetes**.
2. From `backend/`, run `bash scripts/deploy_k8s.sh`. It builds the images, creates random secrets and a local
   certificate on the first run, and starts everything in the namespace `aegis-vision`.
3. Open `https://localhost` (organization app) or `https://localhost:9443` (Super Admin). The browser warns about the
   certificate because it is made on your computer.

The vision worker needs trained model files, which are not in the repository, so the script does not start it. See
`k8s/base/deployments/cv-inference-deploy.yaml`.

## Run with Docker Compose

1. From `backend/`, copy `.env.example` to `.env` and set your own passwords and secrets.
2. Run `bash scripts/make_dev_certificate.sh tls`. On a server, put your real certificate in `tls/tls.crt` and
   `tls/tls.key` instead.
3. Run `docker compose up -d --build`. The addresses are the same as above. Stop the Kubernetes deployment first,
   because both use ports 80, 443 and 9443.
