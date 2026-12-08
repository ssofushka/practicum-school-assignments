"""Opaque session tokens for the future account login flow.

Only SHA-256 digests are persisted. This module does not expose login endpoints
or enable registration; callers must authenticate credentials separately.
"""

import hashlib
import secrets
import time
from pathlib import Path

from practicum import db

SESSION_SECONDS = 60 * 60 * 12
TOKEN_BYTES = 32


def token_digest(token: str) -> str:
    """Hash an opaque token; never write the bearer token to SQLite."""
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def issue_session(database_path: Path, user_id: int, *, now: int | None = None) -> str:
    """Issue a random bearer token for an existing user account."""
    timestamp = int(time.time()) if now is None else now
    token = secrets.token_urlsafe(TOKEN_BYTES)
    db.store_session(database_path, token_digest(token), user_id, timestamp + SESSION_SECONDS)
    return token


def issue_authenticated_session(database_path: Path, user_id: int,
                                expected_password_hash: str) -> str | None:
    token = secrets.token_urlsafe(TOKEN_BYTES)
    if db.store_authenticated_session(database_path, token_digest(token), user_id,
                                      int(time.time()) + SESSION_SECONDS, expected_password_hash):
        return token
    return None


def resolve_session(database_path: Path, token: str, *, now: int | None = None) -> dict | None:
    """Return the account for a valid, unexpired token or None."""
    if not isinstance(token, str) or len(token) != 43:
        return None
    try:
        digest = token_digest(token)
    except UnicodeEncodeError:
        return None
    timestamp = int(time.time()) if now is None else now
    return db.get_session_user(database_path, digest, timestamp)


def end_session(database_path: Path, token: str) -> bool:
    """Revoke one token. Invalid input never changes session state."""
    if not isinstance(token, str) or len(token) != 43:
        return False
    try:
        return db.revoke_session(database_path, token_digest(token))
    except UnicodeEncodeError:
        return False
