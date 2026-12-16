"""Print an argon2 hash for ADMIN_PASSWORD_HASH: `python -m app.hashpw`."""

import getpass

from argon2 import PasswordHasher

pw = getpass.getpass("Password: ")
if pw != getpass.getpass("Repeat: "):
    raise SystemExit("Passwords differ")
# Single quotes stop docker compose from expanding the `$` characters.
print(f"ADMIN_PASSWORD_HASH='{PasswordHasher().hash(pw)}'")
