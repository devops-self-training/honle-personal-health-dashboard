from functools import lru_cache

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://garmin:garmin@db:5432/garmin"

    # Signs session cookies. Generate with `python -m app.genkeys`.
    secret_key: str = "change-me"
    # Encrypts Garmin OAuth tokens at rest (Fernet key).
    fernet_key: str = ""
    admin_username: str = "admin"
    # argon2 hash. Generate with `python -m app.hashpw`.
    admin_password_hash: str = ""
    session_max_age_s: int = 60 * 60 * 24 * 30
    cookie_secure: bool = True

    # Public HTTPS origin, used to build the OAuth redirect URL.
    public_base_url: str = "https://localhost"
    # Secret path segment in webhook URLs registered in the Garmin portal.
    webhook_secret: str = ""

    garmin_client_id: str = ""
    garmin_client_secret: str = ""
    garmin_authorize_url: str = "https://connect.garmin.com/oauth2Confirm"
    garmin_token_url: str = "https://diauth.garmin.com/di-oauth2-service/oauth/token"
    garmin_api_base: str = "https://apis.garmin.com"

    # Optional Garmin Connect Personal API key (same name as Garmin's own client uses).
    # A key saved in Settings takes precedence and is stored encrypted.
    # GARMIN_TOKEN is accepted as an older name for the same setting.
    garmin_personal_api_key: str = Field("", validation_alias=AliasChoices("GARMIN_PERSONAL_API_KEY", "GARMIN_TOKEN"))

    # Secret path segment for the read-only MCP connector used by claude.ai.
    # Empty disables the connector. Generate with `python -m app.genkeys`.
    mcp_secret: str = ""

    # Optional LLM reviews through Cloudflare Workers AI. Off unless both are set.
    # Token: "Workers AI" template, or a custom token with Workers AI Read and Edit.
    cf_account_id: str = ""
    cf_api_token: str = ""
    # Model catalog: https://developers.cloudflare.com/workers-ai/models/
    cf_ai_model: str = "@cf/zai-org/glm-4.7-flash"
    # Output budget; reasoning models spend part of it thinking before the answer.
    cf_ai_max_tokens: int = 4096
    cf_ai_timeout_s: float = 120

    upload_dir: str = "/data/uploads"


@lru_cache
def get_settings() -> Settings:
    return Settings()
