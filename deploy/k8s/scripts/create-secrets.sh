#!/usr/bin/env bash
# Creates or updates the Secrets of the honle-health namespace (not tracked by git or Argo CD):
#   ghcr-pull-secret, postgres, honle-health-secrets, offsite-backup (only with the R2 values)
# Values come from environment variables with the names used in .env.example, plus
# GHCR_USERNAME and GHCR_TOKEN (token with read:packages).
# Off-site backups: R2_ACCOUNT_ID, R2_BUCKET, R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY, BACKUP_PASSWORD.
set -euo pipefail

NAMESPACE="${NAMESPACE:-honle-health}"

required=(GHCR_USERNAME GHCR_TOKEN POSTGRES_PASSWORD SECRET_KEY FERNET_KEY OWNER_EMAIL OIDC_CLIENT_SECRET ADMIN_USERNAME ADMIN_PASSWORD_HASH)
offsite=(R2_ACCOUNT_ID R2_BUCKET R2_ACCESS_KEY_ID R2_SECRET_ACCESS_KEY BACKUP_PASSWORD)
optional=(WEBHOOK_SECRET CF_ACCOUNT_ID CF_API_TOKEN CF_AI_MODEL GARMIN_CLIENT_ID GARMIN_CLIENT_SECRET)

missing=()
for v in "${required[@]}"; do
  [[ -n "${!v:-}" ]] || missing+=("$v")
done
if (( ${#missing[@]} )); then
  echo "Missing required env: ${missing[*]}" >&2
  exit 1
fi
offsite_set=()
for v in "${offsite[@]}"; do
  [[ -z "${!v:-}" ]] || offsite_set+=("$v")
done
if (( ${#offsite_set[@]} && ${#offsite_set[@]} < ${#offsite[@]} )); then
  echo "Off-site backups need all of: ${offsite[*]}" >&2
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
for k in SECRET_KEY FERNET_KEY OWNER_EMAIL OIDC_CLIENT_SECRET ADMIN_USERNAME ADMIN_PASSWORD_HASH "${optional[@]}"; do
  [[ -z "${!k:-}" ]] || printf '%s=%s\n' "$k" "${!k}" >> "$tmp/app.env"
done
apply generic honle-health-secrets --from-env-file="$tmp/app.env"

if (( ${#offsite_set[@]} )); then
  # Names that rclone reads as the settings of a remote called `r2`.
  {
    printf 'RCLONE_CONFIG_R2_ENDPOINT=https://%s.r2.cloudflarestorage.com\n' "$R2_ACCOUNT_ID"
    printf 'RCLONE_CONFIG_R2_ACCESS_KEY_ID=%s\n' "$R2_ACCESS_KEY_ID"
    printf 'RCLONE_CONFIG_R2_SECRET_ACCESS_KEY=%s\n' "$R2_SECRET_ACCESS_KEY"
    printf 'BUCKET=%s\n' "$R2_BUCKET"
    printf 'BACKUP_PASSWORD=%s\n' "$BACKUP_PASSWORD"
  } > "$tmp/offsite.env"
  apply generic offsite-backup --from-env-file="$tmp/offsite.env"
else
  echo "WARNING: no off-site backups: ${offsite[*]} are not set" >&2
fi

echo "Secrets applied in namespace $NAMESPACE. Restart the API to load changes: kubectl -n $NAMESPACE rollout restart deploy/api"
