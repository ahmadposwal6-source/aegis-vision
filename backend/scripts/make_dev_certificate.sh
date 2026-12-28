#!/usr/bin/env bash
# A self-signed certificate for local use. Browsers warn about it; use a real certificate on a server.
#   scripts/make_dev_certificate.sh [folder, default ./tls]
set -euo pipefail
folder="${1:-tls}"
mkdir -p "$folder"
if [ -e "$folder/tls.key" ]; then
  echo "$folder/tls.key already exists; nothing changed."
  exit 0
fi
# MSYS_NO_PATHCONV: Git Bash on Windows must not rewrite "/CN=..." as a path.
MSYS_NO_PATHCONV=1 openssl req -x509 -newkey rsa:2048 -nodes -days 365 -subj "/CN=localhost" \
  -addext "subjectAltName=DNS:localhost,IP:127.0.0.1" -keyout "$folder/tls.key" -out "$folder/tls.crt" 2>/dev/null
chmod 644 "$folder/tls.key"  # the gateway runs as another, unprivileged user
echo "Created $folder/tls.crt and $folder/tls.key"
