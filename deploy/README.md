# Kubernetes deployment

Same setup as `planthor-backend`: kustomize manifests here, images in GHCR, Argo CD in the homelab cluster.

| | |
|---|---|
| URL | `https://health.honle.fun` (Cloudflare Tunnel, ingress-nginx) |
| Namespace | `honle-health` |
| Argo CD app | `honle-health`, path `deploy/k8s/overlays/homelab`, branch `main`, manual sync |
| Images | `ghcr.io/devops-self-training/honle-health-api` and `honle-health-web` |

Run the commands from the repository root with a cluster admin context.

## First install

1. Merge to `main`, then publish the images. Wait for the **Release images** workflow.
   ```bash
   git tag -a v0.1.0 -m v0.1.0 origin/main && git push origin v0.1.0
   ```
2. Create the namespace and the secrets. `.env` has the names from `.env.example`, plus `GHCR_USERNAME` and `GHCR_TOKEN` (token with `read:packages`).
   ```bash
   kubectl apply --server-side -f deploy/k8s/overlays/homelab/namespace.yaml
   ( set -a; source .env; set +a; ./deploy/k8s/scripts/create-secrets.sh )
   ```
   `ADMIN_PASSWORD_HASH` contains `$`: keep it in single quotes in `.env`, or the shell changes it.
   `OIDC_CLIENT_SECRET` must equal `HEALTH_CLIENT_SECRET` in the Dex secrets. `OWNER_EMAIL` must be the email you sign in with through Dex.

   Password login is off here (`PASSWORD_LOGIN_ENABLED` in `configmap.yaml`), so the Dex client `honle-health` must work first.
3. Register the app, then sync `honle-health` in Argo CD.
   ```bash
   kubectl apply -f deploy/k8s/argocd/appproject.yaml -f deploy/k8s/argocd/application.yaml
   ```

The database starts empty. To move existing data, keep the same `FERNET_KEY`, scale `deploy/api` to 0, recreate the `garmin` database from a dump in `postgres-0`, and scale back to 1.

## New release

Push the next tag, wait for the images, set `newTag` in `k8s/overlays/homelab/kustomization.yaml` on `main`, and sync. To roll back, set the old tag; database migrations are not undone.

## Backups

CronJob `postgres-backup` writes a nightly dump to the `postgres-backups` volume and keeps 14 days. An encrypted copy goes to Cloudflare R2 and stays there for 30 days. Without the R2 values the job only logs a warning, and a lost cluster means lost data.

1. Create a private R2 bucket and an R2 API token with **Object Read & Write** for that bucket only.
2. Add `R2_ACCOUNT_ID`, `R2_BUCKET`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY` and a long random `BACKUP_PASSWORD` to `.env`, and run `create-secrets.sh` again.
3. Store `BACKUP_PASSWORD` and `FERNET_KEY` outside the cluster too. Without the first the copies cannot be read, without the second the Garmin keys in them cannot.
4. Run the job once and read its log:
   ```bash
   kubectl -n honle-health create job --from=cronjob/postgres-backup backup-test && kubectl -n honle-health logs -f job/backup-test -c offsite
   ```

To restore, configure the same two rclone remotes (`r2`, and `offsite` of type `crypt` on `r2:<bucket>/honle-health`) and run `rclone copy offsite:garmin-<date>.sql.gz .`.
