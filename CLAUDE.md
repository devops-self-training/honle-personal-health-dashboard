# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

Self-hosted, multi-user dashboard for Garmin health data. FastAPI + PostgreSQL in `backend/`, React + ECharts + MapLibre in `frontend/`, Docker Compose or Kubernetes (`deploy/`) to run it. The README covers setup and features.

## Commands

Run backend commands from `backend/` (uv, Python 3.12):

```sh
uv run pytest                                             # all tests, about 1 minute, on SQLite
uv run pytest tests/test_training.py                      # one file
uv run pytest tests/test_isolation.py::test_every_route_is_covered
uv run ruff check                                         # lint; add --fix for import order
uv add <package>                                          # updates pyproject.toml and uv.lock; CI and Docker use --locked
uv run alembic upgrade head                               # needs Postgres in DATABASE_URL
```

- `tests/test_migration.py` is skipped unless `TEST_POSTGRES_URL` points at a Postgres server, for example `postgresql+psycopg://garmin:ci@localhost:5432/garmin`. CI always runs it.
- `ruff format` has never been applied here and would rewrite most files. Do not run it as part of another change.
- The uv version is pinned in both `backend/Dockerfile` and `.github/workflows/ci.yml`. Change them together.

Frontend, from `frontend/`:

```sh
npm install
npm run dev      # proxies /api and /garmin to localhost:8000
npm run build    # tsc -b, then vite build. This is the only frontend check; there are no tests or linter
```

On pull requests CI only runs the jobs for the parts that changed (`changes` job in `ci.yml`). Pushes to `main` run everything.

## Backend architecture

### User isolation (`app/db.py`)

This is the central rule of the codebase. Every database session is either `user_session(user_id)`, which can only see and write that user's rows, or `system_session()`, which sees everything and is only for sign-in, user management, webhook routing and maintenance.

- Routes get a user session from `Depends(get_db)` and never filter by user themselves. `get_system_db` is for admin routes only.
- In a user session, use ORM queries and `db.add()`. Core statements, raw SQL and `insert()` raise an error, because they would bypass the filter.
- `db.get(Sleep, day)` means this user's row; the user id is added to the key.
- Every model must inherit one of `UserOwned`, `UserKeyed` (primary key is user + one more column), `ActivityChild` or `SystemOnly`.

`tests/test_isolation.py` enforces this. After adding a **route**, add it to `READS`, `WRITES` or `PUBLIC` there. After adding an **MCP tool**, add it to `TOOLS`. After adding a **table with user data**, add a row to `fill()`.

### Data flow

Three sources write through the same upserts in `app/ingest/normalize.py`, which skip `None` values, so partial records from different sources merge instead of erasing each other:

1. `app/garmin/personal.py`: sync with a per-user Garmin Personal API key. The README still describes an older token login (`app.garmin_login`), which no longer exists.
2. `app/ingest/fit.py`: uploaded `.fit` files and Garmin export zips.
3. `app/garmin/webhooks.py`: pushes from the official API. The raw body is stored in `raw_payload` first, then `mapping.py` maps it in a background task. After a mapping fix, failed payloads can be replayed from Settings.

Activities are merged by UTC start time. New samples only replace existing ones when there are more of them, and that clears the cached `BestEffort` rows.

`app/insights/` holds the calculations (sleep rules, training load, records, journal effects). `app/claude_data.py` builds compact views of the same data, shared by three consumers: the "Copy for Claude" prompts, the MCP tools in `app/mcp_server.py`, and the Cloudflare Workers AI reviews. Journal notes are deliberately left out of all of them; only tags are included.

### Conventions that are easy to break

- **Times** in the database are UTC without tzinfo. Use `utc_now()` and `utc_from_epoch()` from `normalize.py`; mixing in aware datetimes raises `TypeError`. Local time is the UTC value plus `tz_offset_s` (see `local_day()`). Days (`date` columns) are the user's local days.
- **Background work** uses FastAPI `BackgroundTasks` with a `Job` row for progress. Tasks take ids and open their own session, never the request's. They die with the process, and startup marks unfinished jobs as failed.
- **Migrations** are written by hand in `alembic/versions/` with sequential ids (`0010`, `0011`, ...). The SQLite tests use `create_all`, so a missing migration only shows up in the Postgres test.
- **MCP** requests are authenticated by the token in the URL path, which sets a context variable that `_with_db` reads. URLs under `/mcp/` and `/garmin/push/` contain secrets, and `app/security.py` masks them in logs.
- `app/security.py` rejects cross-site writes and refuses to start with a `SECRET_KEY` under 32 characters.

## Frontend architecture

- `lib/useApi.ts` loads data (its `state` goes into `<State>` from `components/Card.tsx`), `lib/useAction.ts` runs one write and reports through `<Note>`, and `lib/api.ts` is the only fetch wrapper; a 401 there signs the user out in `App.tsx`. There is no state library.
- View settings such as range, filters and page live in the URL through `lib/useQuery.ts`.
- Response types in `lib/types.ts` are written by hand. Update them when an API response changes.
- Pages are lazy-loaded in `App.tsx` so that ECharts and MapLibre stay out of the first load.
- The Content Security Policy is in `frontend/Caddyfile`. A new external host needs an entry there, and the Vite dev server does not apply the policy.

## Release and deployment

Pushing a tag `vX.Y.Z` on a `main` commit builds both images. Nothing is deployed until `newTag` changes in `deploy/k8s/overlays/homelab/kustomization.yaml`. **Merging a change under `deploy/k8s` to `main` deploys it to the live cluster**, because Argo CD syncs automatically. The API container runs `alembic upgrade head` on start, and rolling back the tag does not undo migrations. Details are in `deploy/README.md`.
