#!/usr/bin/env bash
# Builds the images and deploys to Docker Desktop's Kubernetes. Safe to run again: secrets and data are kept.
#   scripts/deploy_k8s.sh
set -euo pipefail
cd "$(dirname "$0")/.."
context="${KUBE_CONTEXT:-docker-desktop}"
k() { kubectl --context "$context" "$@"; }
ns() { k -n aegis-vision "$@"; }

docker build -q -t aegis/core-api -f services/core_api/Dockerfile .
docker build -q -t aegis/video-ingestion -f services/video_ingestion/Dockerfile .
docker build -q -t aegis/storage-retention -f services/storage_retention_daemon/Dockerfile .
docker build -q -t aegis/web -f docker/web/Dockerfile ..

k apply -f k8s/base/namespaces/namespace.yaml
if ! ns get secret aegis-secrets >/dev/null 2>&1; then
  owner=$(openssl rand -hex 24) app=$(openssl rand -hex 24) platform=$(openssl rand -hex 24)
  # From standard input, so that no password appears in a process list.
  ns apply -f - <<VALUES
apiVersion: v1
kind: Secret
metadata: { name: aegis-secrets }
stringData:
  POSTGRES_USER: "cctv_owner"
  POSTGRES_PASSWORD: "$owner"
  APP_DB_PASSWORD: "$app"
  PLATFORM_DB_PASSWORD: "$platform"
  DATABASE_URL: "postgresql+asyncpg://cctv_app:$app@postgres:5432/cctv_security"
  PLATFORM_DATABASE_URL: "postgresql+asyncpg://cctv_platform:$platform@postgres:5432/cctv_security"
  MIGRATION_DATABASE_URL: "postgresql+psycopg://cctv_owner:$owner@postgres:5432/cctv_security"
  JWT_SECRET_KEY: "$(openssl rand -hex 32)"
  DETECTION_INGEST_TOKEN: "$(openssl rand -hex 32)"
  INTERNAL_SERVICE_TOKEN: "$(openssl rand -hex 32)"
  SUPER_ADMIN_USERNAME: "admin"
  SUPER_ADMIN_PASSWORD: "$(openssl rand -hex 12)"
VALUES
fi
if ! ns get secret aegis-tls >/dev/null 2>&1; then
  bash scripts/make_dev_certificate.sh tls
  ns create secret tls aegis-tls --cert=tls/tls.crt --key=tls/tls.key
fi
# Windows line endings would stop these scripts in the container.
rm -rf .init-lf && mkdir .init-lf
for f in docker/postgres/init/*; do tr -d '\r' < "$f" > ".init-lf/$(basename "$f")"; done
ns create configmap postgres-init --from-file=.init-lf --dry-run=client -o yaml | k apply -f -
rm -rf .init-lf
k apply -k k8s/overlays/dev
ns rollout restart deployment core-api web video-ingestion storage-retention >/dev/null  # use the new images
for d in core-api web video-ingestion storage-retention; do ns rollout status "deployment/$d" --timeout=300s; done
echo
echo "Organization web app: https://localhost        Super Admin: https://localhost:9443  (user: admin)"
echo "Super Admin password: kubectl --context $context -n aegis-vision get secret aegis-secrets -o jsonpath='{.data.SUPER_ADMIN_PASSWORD}' | base64 -d"
