"""Profile pictures, copied from the identity provider at sign-in.

The app serves its own copy, so pages never load images from another site, and a
provider that is down does not leave a broken image.
"""

import hashlib
import logging

import httpx

from app.db import system_session
from app.models import User

log = logging.getLogger(__name__)

MAX_BYTES = 512 * 1024
# Raster formats only: an SVG can contain scripts.
TYPES = {"image/png", "image/jpeg", "image/webp", "image/gif"}
TIMEOUT_S = 5


def download(url: str) -> tuple[bytes, str] | None:
    """The picture and its type, or None if it is missing, too large or not a picture."""
    if not url.startswith("https://"):
        return None
    # No redirects: only the host the identity provider named is asked.
    with httpx.stream("GET", url, timeout=TIMEOUT_S, follow_redirects=False) as resp:
        if resp.status_code != 200:
            return None
        kind = resp.headers.get("content-type", "").split(";")[0].strip().lower()
        if kind not in TYPES:
            return None
        data = bytearray()
        for chunk in resp.iter_bytes():
            data += chunk
            if len(data) > MAX_BYTES:
                return None
    return bytes(data), kind


def refresh(user_id: int, url: str | None) -> None:
    """Store the current picture. A failure keeps the previous one and never stops a sign-in."""
    if not url:
        return
    try:
        found = download(url)
    except httpx.HTTPError as exc:
        log.warning("could not download the profile picture: %s", exc)
        return
    if found is None:
        log.warning("the profile picture is not a usable image")
        return
    data, kind = found
    with system_session() as db:
        user = db.get(User, user_id)
        if user is None:
            return
        user.avatar, user.avatar_type = data, kind
        user.avatar_hash = hashlib.sha256(data).hexdigest()[:16]
        db.commit()


def url_for(user: User) -> str | None:
    return f"/api/account/avatar?v={user.avatar_hash}" if user.avatar_hash else None
