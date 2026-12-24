#!/usr/bin/env bash
# Creates or updates the Secrets of the honle-health namespace (not tracked by git or Argo CD):
#   ghcr-pull-secret, postgres, honle-health-secrets
# Values come from environment variables with the names used in .env.example, plus
# GHCR_USERNAME and GHCR_TOKEN (token with read:packages).
set -euo pipefail

NAMESPACE="${NAMESPACE:-honle-health}"

required=(GHCR_USERNAME GHCR_TOKEN POSTGRES_PASSWORD SECRET_KEY FERNET_KEY ADMIN_USERNAME ADMIN_PASSWORD_HASH)
optional=(WEBHOOK_SECRET MCP_SECRET CF_ACCOUNT_ID CF_API_TOKEN CF_AI_MODEL
  GARMIN_PERSONAL_API_KEY GARMIN_TOKEN GARMIN_CLIENT_ID GARMIN_CLIENT_SECRET)

missing=()
for v in "${required[@]}"; do
  [[ -n "${!v:-}" ]] || missing+=("$v")
done
if (( ${#missing[@]} )); then
  echo "Missing required env: ${missing[*]}" >&2
  exit 1
fi
# The password is embedded in a connection URL.
if [[ ! "$POSTGRES_PASSWORD" =~ ^[A-Za-z0-9_-]+$ ]]; then
  echo "POSTGRES_PASSWORD may only contain letters, digits, '-' and '_'" >&2
  exit 1
fi

# Files with mode 600 instead of command-line arguments, which other processes can read.
umask 077
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

apply() { kubectl create secret "$@" --namespace "$NAMESPACE" --dry-run=client -o yaml | kubectl apply --server-side --force-conflicts -f -; }

auth="$(printf '%s:%s' "$GHCR_USERNAME" "$GHCR_TOKEN" | base64 | tr -d '\n')"
printf '{"auths":{"ghcr.io":{"auth":"%s"}}}' "$auth" > "$tmp/docker.json"
apply generic ghcr-pull-secret --type=kubernetes.io/dockerconfigjson --from-file=.dockerconfigjson="$tmp/docker.json"

printf 'password=%s\n' "$POSTGRES_PASSWORD" > "$tmp/postgres.env"
apply generic postgres --from-env-file="$tmp/postgres.env"

printf 'DATABASE_URL=postgresql+psycopg://garmin:%s@postgres:5432/garmin\n' "$POSTGRES_PASSWORD" > "$tmp/app.env"
for k in SECRET_KEY FERNET_KEY ADMIN_USERNAME ADMIN_PASSWORD_HASH "${optional[@]}"; do
  [[ -z "${!k:-}" ]] || printf '%s=%s\n' "$k" "${!k}" >> "$tmp/app.env"
done
apply generic honle-health-secrets --from-env-file="$tmp/app.env"

echo "Secrets applied in namespace $NAMESPACE. Restart the API to load changes: kubectl -n $NAMESPACE rollout restart deploy/api"
