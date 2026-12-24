"""Encrypts Garmin keys and tokens at rest."""

from cryptography.fernet import Fernet, MultiFernet

from app.config import get_settings


def _fernet() -> MultiFernet:
    """FERNET_KEY may list several keys, newest first: all can decrypt, the first encrypts."""
    keys = [k.strip() for k in get_settings().fernet_key.split(",") if k.strip()]
    if not keys:
        raise RuntimeError("FERNET_KEY is not set; run `python -m app.genkeys`")
    return MultiFernet([Fernet(k.encode()) for k in keys])


def encrypt(value: str) -> str:
    return _fernet().encrypt(value.encode()).decode()


def decrypt(value: str) -> str:
    return _fernet().decrypt(value.encode()).decode()


def rotate(value: str) -> str:
    """Encrypt again with the newest key."""
    return _fernet().rotate(value.encode()).decode()
