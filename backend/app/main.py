import contextlib
import logging

from fastapi import FastAPI
from mcp.server.transport_security import TransportSecuritySettings

from app import auth, clock, i18n, security, users
from app.api import admin, claude, data, journal, training
from app.api import users as users_api
from app.db import system_session
from app.garmin import webhooks
from app.mcp_server import TokenAuth, mcp

logging.basicConfig(level=logging.INFO)
security.install_log_filter()


def _build_mcp_app():
    # Stateless JSON mode: every MCP request is independent, nothing to clean up.
    # Host checks are off because the app sits behind Caddy on the user's own domain;
    # access is controlled by the token in the path.
    return mcp.streamable_http_app(
        streamable_http_path="/",
        stateless_http=True,
        json_response=True,
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )


mcp_app = TokenAuth()


def _fail_interrupted_jobs() -> None:
    """Background jobs die with the process; don't leave them 'running' forever (that blocks new syncs)."""
    from app.models import Job

    try:
        with system_session() as db:
            db.query(Job).filter(Job.status.in_(["queued", "running"])).update(
                {"status": "error", "detail": "Interrupted by an app restart. Start it again."}, synchronize_session=False
            )
            db.commit()
    except Exception:
        logging.getLogger(__name__).warning("could not reset interrupted jobs", exc_info=True)


@contextlib.asynccontextmanager
async def lifespan(_app: FastAPI):
    security.check_secret_key()
    with system_session() as db:
        users.ensure_owner(db)
    _fail_interrupted_jobs()
    # A mounted sub-app's own lifespan does not run, so start the MCP session manager here.
    mcp_app.app = _build_mcp_app()
    async with mcp.session_manager.run():
        yield
    mcp_app.app = None


app = FastAPI(title="Garmin Dashboard", docs_url="/api/docs", openapi_url="/api/openapi.json", lifespan=lifespan)
app.include_router(auth.router)
app.include_router(users_api.router)
app.include_router(data.router)
app.include_router(training.router)
app.include_router(journal.router)
app.include_router(admin.router)
app.include_router(webhooks.router)
app.include_router(claude.router)

app.mount("/mcp", mcp_app)
app.add_middleware(i18n.LanguageMiddleware)
app.add_middleware(clock.ClockMiddleware)
app.add_middleware(security.SecurityMiddleware)


@app.get("/api/health")
def health():
    return {"ok": True}
