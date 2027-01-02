# Garmin Dashboard

Self-hosted personal dashboard for Garmin data: activities, daily health, sleep (with recommendations), body/HRV, a month calendar with habits, training load, personal records, goals and a daily journal.

Data comes in three ways:

1. **Personal Garmin token** (recommended to start): log in once, paste a token, click **Sync now**. Uses the unofficial [`python-garminconnect`](https://github.com/cyberjunky/python-garminconnect) library. No developer approval needed.
2. **File import**: `.fit` activity files or the Garmin account export `.zip`.
3. **Garmin Connect Developer Program API** (Health + Activity API): push webhooks plus a history backfill. Requires an approved developer application.

Stack: FastAPI + PostgreSQL (backend), React + ECharts + MapLibre (frontend), Caddy (HTTPS + static files), Docker Compose.

## Deploy

Requirements: a server with Docker, a domain whose DNS A record points at it, and ports 80/443 open.

1. Create the config file:
   ```sh
   cp .env.example .env
   ```
2. Generate secrets and paste the output lines into `.env`:
   ```sh
   docker compose run --rm --no-deps api python -m app.genkeys
   ```
3. Generate your login password hash and paste the output line into `.env`:
   ```sh
   docker compose run --rm --no-deps api python -m app.hashpw
   ```
4. Set `OWNER_EMAIL` (your email; you become the first admin), `DOMAIN`, `POSTGRES_PASSWORD` and `TZ` (your time zone, for example `Asia/Ho_Chi_Minh`) in `.env`. The app uses the time zone of each person's browser; `TZ` is for everything without a browser, such as the Claude connector. Without it that part uses UTC.
5. Start everything:
   ```sh
   docker compose up -d --build
   ```
6. Open `https://<DOMAIN>` and sign in. Caddy gets a Let's Encrypt certificate automatically.

For local testing use `DOMAIN=localhost`; Caddy then uses a self-signed certificate.

## Users

Every user has their own Garmin key, data, settings, journal, reviews and Claude connector. Nobody can see the data of others, not even an admin.

- An admin invites people by email in **Settings → Users**, and can disable or delete them there. Deleting a user deletes all their data.
- Invited people sign in with single sign-on. The email at the identity provider must be verified and match the invite.
- The first admin can also use the password from `.env`.
- Every user can delete their own account in **Settings → Account**. Nightly backups keep a copy for 14 days.

### Single sign-on

Works with any OpenID Connect provider that signs with RS256, for example [Dex](https://dexidp.io) in front of GitHub and Google.

1. Register a client at the provider with the redirect URL `https://<DOMAIN>/api/auth/callback`.
2. Set `OIDC_ISSUER` (exactly as the provider reports it), `OIDC_CLIENT_ID` and `OIDC_CLIENT_SECRET` in `.env`. `OWNER_EMAIL` must be the email you sign in with.
3. Restart, sign in with SSO, and check that you see your data. Then set `PASSWORD_LOGIN_ENABLED=false`. Set it to `true` again if the provider is ever down.

Signing in with GitHub and with Google opens the same account when both have the invited email.

The profile picture is copied at each sign-in from the provider's `picture` claim. Dex sends none, so with Dex add `federated:id` to `OIDC_SCOPES` (`openid email profile federated:id`): a sign-in through a Dex connector with the id `github` then brings the GitHub avatar.

### Upgrading from a version with one user

1. Keep a backup: `docker compose exec db pg_dump -U garmin garmin | gzip > before-multi-user.sql.gz`.
2. Set `OWNER_EMAIL` in `.env`. The upgrade gives all existing data to this user, and stops without changes if it is missing.
3. Run `docker compose up -d --build` and sign in again.
4. If your Garmin key was in `.env` (`GARMIN_PERSONAL_API_KEY` or `GARMIN_TOKEN`), save it in Settings and remove it from `.env`.
5. `MCP_SECRET` is gone. Create a connector URL in **Settings → Claude connector** and replace the connector in claude.ai.

### Replacing the encryption key

Put the new key first (`FERNET_KEY=<new>,<old>`) and restart. Run `docker compose exec api python -m app.rotate_keys`. Then remove the old key and restart. Old backups still need the old key.

## Personal Garmin token

1. Create a token. Run this on the server and log in with your Garmin email, password and MFA code:
   ```sh
   docker compose run --rm --no-deps api python -m app.garmin_login
   ```
2. Copy the printed JSON into **Settings → Personal Garmin token → Save token**. The app checks the token with Garmin, then stores it encrypted. It refreshes the token after each sync.
3. Click **Sync now**. The first sync pulls the last 30 days. Later syncs continue from the last sync date. To pull a longer history, enter a value in **Days back**.

Each sync downloads, per day: the daily summary, all-day heart rate, sleep, HRV, and VO2 max (once a week). It also downloads weight data for the range, and the original FIT file of each new activity (route, heart rate, pace).

Things to know:
- The token gives full access to your Garmin account. Treat it like a password: never commit it or share it.
- This is not an official Garmin API, and it may break when Garmin changes its login. If a sync fails with `GarminConnectAuthenticationError`, run `app.garmin_login` again and save the new token.
- Sync is manual and paced at about 2 requests per second. A long history (for example 365 days) takes several minutes. Avoid repeated long syncs: Garmin may rate-limit the account (`GarminConnectTooManyRequestsError`).
- Each user saves their own token. There is no shared token in `.env`.

## Connect the official Garmin API

1. Apply at the Garmin Connect Developer Program. Approval is not guaranteed for individuals.
2. Put `GARMIN_CLIENT_ID` and `GARMIN_CLIENT_SECRET` in `.env`, then run `docker compose up -d`.
3. In the app, go to **Settings → Show Garmin portal setup values**. In the Garmin portal, register:
   - the redirect URL,
   - one push endpoint URL per summary type (they contain your `WEBHOOK_SECRET`, keep them private).
4. Click **Connect Garmin**, then **Request history backfill**. History arrives through the webhooks over the following minutes to hours.

The OAuth and API endpoint URLs are settings in `backend/app/config.py`. Check them against Garmin's current docs once you have portal access.

## Import files

**Settings → Import files** accepts:
- `.fit` activity files (route, heart rate, speed, elevation).
- The Garmin export `.zip` (Garmin Connect → Account → Data Management → Export Your Data). The import reads activity FIT files, daily summaries (`UDSFile*.json`) and sleep (`*sleepData*.json`).

An activity seen from both the API and a FIT file is merged by start time.

## Review with Claude

Both options use your own claude.ai login. The app holds no Anthropic API key and adds no extra billing.

- **Review with Claude buttons** (Dashboard and each activity): copy your data plus a review prompt to the clipboard and open claude.ai in a new tab. Paste it there. Works on localhost.
- **Claude connector**: claude.ai reads your data directly through a MCP endpoint that only opens your own data. Then you can ask, in any chat, "review my last run" or "how was my recovery this month?".
  1. The site must be on a public HTTPS domain; claude.ai cannot reach `localhost`.
  2. Create a URL in **Settings → Claude connector** and copy it. It is shown only once.
  3. In claude.ai, go to Settings → Connectors → Add custom connector. Paste the URL and leave the OAuth fields empty.
  4. In a chat, turn on the connector from the tools menu.

  Tools: `list_activities`, `get_activity` (splits, HR zones, drift, readiness, comparison, saved reviews), `get_overview`, `get_daily_health`, `get_body_metrics`, and `save_activity_review`. The last one is the only tool that writes anything, and it only adds a review to an activity.

**Saving reviews:** each activity page has a **Reviews** section. Paste Claude's answer there, or ask Claude in a connector chat to "save this review". Saved reviews are stored with the activity, and Claude sees the latest 3 the next time it reviews that activity.
  Access control is the secret URL. Anyone who has it can read your health data, so keep it private. To revoke it, turn the connector off or create a new URL in Settings.

**Reviews with Cloudflare Workers AI (optional):** set `CF_ACCOUNT_ID` and `CF_API_TOKEN` in `.env` and restart the API. Create the token in the Cloudflare dashboard under My Profile > API Tokens with the "Workers AI" template, or as a custom token with Workers AI Read and Edit. Activity pages then get a **Review with Workers AI** button, which saves the answer as a review. The Health and Sleep pages get a review of the selected range. Each user must first turn on **Settings → AI reviews**; it is off for new users. The reviews use the same prompts as "Copy for Claude", and that data is sent to Cloudflare for inference. `CF_AI_MODEL` picks the model (default `@cf/zai-org/glm-4.7-flash`; see the [model catalog](https://developers.cloudflare.com/workers-ai/models/)).

## Data notes

- HRV, VO2 max and body composition charts need the personal token sync or the official API. File import does not fill them.
- Sleep recommendations are rule-based and show the numbers behind each one. They are general guidance, not medical advice. Set your sleep target and max HR in **Settings → Preferences**.

- Training load is Banister TRIMP: minutes of activity weighted by average heart rate, from the max and resting heart rate in Settings. It compares the last 7 days with the average week of the last 28 days. Activities without heart rate are not counted.
- Personal records (1, 5 and 10 km) are the fastest stretch inside any run, pauses included. The first time you open the Training page, the app reads every run, which can take a while with a long history.
- Journal tags are included in AI reviews and the Claude connector. Journal notes are not.

## Development

```sh
# Backend tests and lint. uv (https://docs.astral.sh/uv/) installs Python 3.12 and the locked packages.
cd backend && uv run pytest && uv run ruff check

# Frontend dev server (proxies /api and /garmin to localhost:8000)
cd frontend && npm install && npm run dev
```

Everything that reads or writes user data goes through `user_session()` in `backend/app/db.py`, which filters every query by user. `backend/tests/test_isolation.py` calls every route and MCP tool as another user, and fails when a new one is missing from its tables.

CI also scans the code with SonarQube Cloud (`sonar-project.properties`). It needs a `SONAR_TOKEN` repository secret and is skipped without one.

Raw webhook bodies are kept in the `raw_payload` table. After fixing a mapping bug, use **Settings → Retry failed payloads** to reprocess them.

Backups: the `backup` service writes a nightly `pg_dump` to `./backups` and keeps 14 days.
