"""Single-use student invitations; only token digests are persisted."""
import hashlib
import secrets
import time
from pathlib import Path

from practicum.db import connection


def initialize(database: Path) -> None:
    with connection(database) as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS student_invitations (
            token_hash TEXT PRIMARY KEY,
            expires_at INTEGER NOT NULL,
            used_at INTEGER
        )""")


def digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def issue(database: Path, lifetime: int = 86400) -> str:
    if not 1 <= lifetime <= 604800:
        raise ValueError("Invitation lifetime must be between 1 second and 7 days")
    token = secrets.token_urlsafe(32)
    with connection(database) as conn:
        conn.execute("INSERT INTO student_invitations(token_hash, expires_at) VALUES (?, ?)",
                     (digest(token), int(time.time()) + lifetime))
    return token


def register(database: Path, token: str, username: str, password_hash: str) -> dict | None:
    """Consume the invitation and insert the account in one transaction."""
    now = int(time.time())
    with connection(database) as conn:
        updated = conn.execute(
            "UPDATE student_invitations SET used_at = ? WHERE token_hash = ? "
            "AND used_at IS NULL AND expires_at > ?", (now, digest(token), now))
        if updated.rowcount != 1:
            return None
        cursor = conn.execute(
            "INSERT INTO users(username, password_hash, role) VALUES (?, ?, 'student')",
            (username, password_hash))
        return dict(conn.execute(
            "SELECT id, username, role, created_at FROM users WHERE id = ?",
            (cursor.lastrowid,)).fetchone())
