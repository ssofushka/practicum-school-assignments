"""Persistent per-username throttling for demo account login.

The throttle key is a SHA-256 digest of the normalized username, not a
password, IP address, or raw username. It works across application workers.
"""

import hashlib
import time
from pathlib import Path

from practicum import db

MAX_FAILURES = 5
WINDOW_SECONDS = 15 * 60


def _subject(username: str) -> str:
    return hashlib.sha256(username.strip().casefold().encode("utf-8")).hexdigest()


def retry_after(database_path: Path, username: str, *, now: int | None = None) -> int:
    """Return remaining lockout seconds, or zero when login may be attempted."""
    timestamp = int(time.time()) if now is None else now
    with db.connection(database_path) as connection:
        row = connection.execute(
            "SELECT failures, first_failure_at FROM login_attempts WHERE subject_hash = ?",
            (_subject(username),),
        ).fetchone()
    if row is None or row["failures"] < MAX_FAILURES:
        return 0
    remaining = WINDOW_SECONDS - (timestamp - row["first_failure_at"])
    return max(0, remaining)


def record_failure(database_path: Path, username: str, *, now: int | None = None) -> None:
    """Atomically increment failures, restarting the window when it expires."""
    timestamp = int(time.time()) if now is None else now
    with db.connection(database_path) as connection:
        connection.execute(
            """
            INSERT INTO login_attempts(subject_hash, failures, first_failure_at)
            VALUES (?, 1, ?)
            ON CONFLICT(subject_hash) DO UPDATE SET
                failures = CASE
                    WHEN excluded.first_failure_at - login_attempts.first_failure_at >= ?
                    THEN 1 ELSE login_attempts.failures + 1 END,
                first_failure_at = CASE
                    WHEN excluded.first_failure_at - login_attempts.first_failure_at >= ?
                    THEN excluded.first_failure_at ELSE login_attempts.first_failure_at END
            """,
            (_subject(username), timestamp, WINDOW_SECONDS, WINDOW_SECONDS),
        )


def clear_failures(database_path: Path, username: str) -> None:
    """Forget failed attempts after successful authentication."""
    with db.connection(database_path) as connection:
        connection.execute(
            "DELETE FROM login_attempts WHERE subject_hash = ?",
            (_subject(username),),
        )
