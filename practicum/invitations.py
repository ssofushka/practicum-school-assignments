"""Single-use student invitations; only token digests are persisted."""
import hashlib
import secrets
import time
from pathlib import Path

from practicum.db import connection


def initialize(database: Path) -> None:
    with connection(database) as conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("""CREATE TABLE IF NOT EXISTS student_invitations (
            token_hash TEXT PRIMARY KEY,
            expires_at INTEGER NOT NULL,
            used_at INTEGER
        )""")
        columns = {row["name"] for row in conn.execute("PRAGMA table_info(student_invitations)")}
        if "group_id" not in columns:
            conn.execute("ALTER TABLE student_invitations ADD COLUMN group_id INTEGER REFERENCES study_groups(id)")


def digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def issue(database: Path, lifetime: int = 86400, *, group_id: int | None = None, teacher_id: int | None = None) -> str:
    if not 1 <= lifetime <= 604800:
        raise ValueError("Invitation lifetime must be between 1 second and 7 days")
    token = secrets.token_urlsafe(32)
    with connection(database) as conn:
        conn.execute("BEGIN IMMEDIATE")
        if group_id is not None and conn.execute(
            "SELECT 1 FROM study_groups WHERE id = ? AND teacher_id = ?", (group_id, teacher_id)
        ).fetchone() is None:
            raise LookupError("Group not found")
        conn.execute("INSERT INTO student_invitations(token_hash, expires_at, group_id) VALUES (?, ?, ?)",
                     (digest(token), int(time.time()) + lifetime, group_id))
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
        group_id = conn.execute("SELECT group_id FROM student_invitations WHERE token_hash = ?",
                                (digest(token),)).fetchone()["group_id"]
        if group_id is not None:
            conn.execute("INSERT INTO group_members(group_id, student_id) VALUES (?, ?)",
                         (group_id, cursor.lastrowid))
        return dict(conn.execute(
            "SELECT id, username, role, created_at FROM users WHERE id = ?",
            (cursor.lastrowid,)).fetchone())
