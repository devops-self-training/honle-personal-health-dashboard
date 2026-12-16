"""Print fresh secrets for .env: `python -m app.genkeys`."""

import secrets

from cryptography.fernet import Fernet

print(f"SECRET_KEY={secrets.token_urlsafe(48)}")
print(f"FERNET_KEY={Fernet.generate_key().decode()}")
print(f"WEBHOOK_SECRET={secrets.token_urlsafe(24)}")
print(f"MCP_SECRET={secrets.token_urlsafe(32)}")
