import contextlib
import logging

from fastapi import FastAPI
from mcp.server.transport_security import TransportSecuritySettings

from app import auth
from app.api import admin, claude, data, journal, training
from app.config import get_settings
from app.db import SessionLocal
from app.garmin import webhooks
from app.mcp_server import mcp

logging.basicConfig(level=logging.INFO)



def _build_mcp_app():
    # Stateless JSON mode: every MCP request is independent, nothing to clean up.
    # Host checks are off because the app sits behind Caddy on the user's own domain;
    # access is controlled by the secret path.
    return mcp.streamable_http_app(
        streamable_http_path="/",
        stateless_http=True,
        json_response=True,
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )


class _McpProxy:
    """Mounted once; points at the MCP app built for the current app start.

    The MCP session manager can run only once per instance, so each startup
    (lifespan) builds a fresh MCP app instead of reusing one from import time.
    """

    def __init__(self):
        self.app = None

    async def __call__(self, scope, receive, send):
        if self.app is None:
            raise RuntimeError("MCP app not started")
        await self.app(scope, receive, send)


mcp_proxy = _McpProxy()


def _fail_interrupted_jobs() -> None:
    """Background jobs die with the process; don't leave them 'running' forever (that blocks new syncs)."""
    from app.models import Job

    db = SessionLocal()
    try:
        db.query(Job).filter(Job.status.in_(["queued", "running"])).update(
            {"status": "error", "detail": "Interrupted by an app restart. Start it again."}, synchronize_session=False
        )
        db.commit()
    except Exception:
        logging.getLogger(__name__).warning("could not reset interrupted jobs", exc_info=True)
    finally:
        db.close()


@contextlib.asynccontextmanager
async def lifespan(_app: FastAPI):
    _fail_interrupted_jobs()
    # A mounted sub-app's own lifespan does not run, so start the MCP session manager here.
    mcp_proxy.app = _build_mcp_app()
    async with mcp.session_manager.run():
        yield
    mcp_proxy.app = None


app = FastAPI(title="Garmin Dashboard", docs_url="/api/docs", openapi_url="/api/openapi.json", lifespan=lifespan)
app.include_router(auth.router)
app.include_router(data.router)
app.include_router(training.router)
app.include_router(journal.router)
app.include_router(admin.router)
app.include_router(webhooks.router)
app.include_router(claude.router)

if get_settings().mcp_secret:
    app.mount(f"/mcp/{get_settings().mcp_secret}", mcp_proxy)


@app.get("/api/health")
def health():
    return {"ok": True}
