from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Required: set DATABASE_URL in the environment. No default, so no password lives in the code.
    database_url: str

    # Signs session cookies. Generate with `python -m app.genkeys`.
    secret_key: str = "change-me"
    # Encrypts Garmin keys and tokens at rest. Comma-separated Fernet keys, newest first (see app/rotate_keys.py).
    fernet_key: str = ""
    # Email of the first admin. Data from before multi-user support goes to this user.
    owner_email: str = ""

    # Single sign-on. Off unless all three are set. Redirect URL: <public_base_url>/api/auth/callback
    oidc_issuer: str = ""
    oidc_client_id: str = ""
    oidc_client_secret: str = ""
    # Space-separated. With Dex, add "federated:id": then a GitHub sign-in brings the GitHub profile picture.
    oidc_scopes: str = "openid email profile"

    # Password login for the first admin. Turn it off where single sign-on works.
    password_login_enabled: bool = True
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
    # Largest Garmin export, sent in parts.
    max_upload_bytes: int = 4 * 1024**3


@lru_cache
def get_settings() -> Settings:
    return Settings()
