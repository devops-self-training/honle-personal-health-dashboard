"""Encrypt all stored Garmin keys with the newest FERNET_KEY: `python -m app.rotate_keys`.

1. Put the new key first: FERNET_KEY=<new>,<old>, and restart the API.
2. Run this command.
3. Remove the old key from FERNET_KEY and restart.
"""

from app.crypto import rotate
from app.db import system_session
from app.models import GarminAccount

COLUMNS = ("personal_token_enc", "access_token_enc", "refresh_token_enc")


def main() -> int:
    count = 0
    with system_session() as db:
        for account in db.query(GarminAccount):
            for column in COLUMNS:
                if getattr(account, column):
                    setattr(account, column, rotate(getattr(account, column)))
                    count += 1
        db.commit()
    return count


if __name__ == "__main__":
    print(f"Encrypted {main()} values with the newest key")
