"""Account profile and password changes; never return credential material."""
import time
from pathlib import Path

from practicum import db, sessions
from practicum.passwords import hash_password, verify_password


def profile(database: Path, user_id: int) -> dict | None:
    with db.connection(database) as conn:
        row = conn.execute(
            "SELECT id, username, role, created_at FROM users WHERE id = ?", (user_id,)
        ).fetchone()
        return dict(row) if row else None


def change_password(database: Path, user_id: int, token: str,
                    current: str, replacement: str) -> str:
    """Verify current credentials, then atomically replace hash and revoke sessions.

    A concurrent password change or logout invalidates the update. The caller
    must authenticate again after success.
    """
    with db.connection(database) as conn:
        row = conn.execute("SELECT password_hash FROM users WHERE id = ?", (user_id,)).fetchone()
    if row is None or not verify_password(current, row["password_hash"]):
        return "incorrect"
    previous = row["password_hash"]
    updated = hash_password(replacement)
    with db.connection(database) as conn:
        conn.execute("BEGIN IMMEDIATE")
        changed = conn.execute(
            """UPDATE users SET password_hash = ?
               WHERE id = ? AND password_hash = ? AND EXISTS (
                   SELECT 1 FROM sessions WHERE user_id = users.id
                   AND token_hash = ? AND expires_at > ?
               )""",
            (updated, user_id, previous, sessions.token_digest(token), int(time.time())),
        ).rowcount
        if not changed:
            return "expired"
        conn.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
    return "changed"
