"""SQLite persistence for assignments and student submissions."""

import sqlite3
from contextlib import contextmanager
from pathlib import Path


SCHEMA = """
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS assignments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    subject TEXT NOT NULL,
    description TEXT NOT NULL,
    archived INTEGER NOT NULL DEFAULT 0 CHECK (archived IN (0, 1)),
    due_at TEXT DEFAULT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS submissions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    assignment_id INTEGER NOT NULL REFERENCES assignments(id),
    student_name TEXT NOT NULL,
    user_id INTEGER REFERENCES users(id),
    answer TEXT NOT NULL,
    submitted_at TEXT NOT NULL DEFAULT (datetime('now')),
    review_status TEXT NOT NULL DEFAULT 'pending' CHECK (review_status IN ('pending', 'accepted', 'revision')),
    teacher_comment TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('teacher', 'student')),
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    expires_at INTEGER NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS login_attempts (
    subject_hash TEXT PRIMARY KEY,
    failures INTEGER NOT NULL CHECK (failures >= 1),
    first_failure_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id);
CREATE INDEX IF NOT EXISTS idx_submissions_assignment
ON submissions(assignment_id);
"""


@contextmanager
def connection(database_path: Path):
    database_path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(database_path, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def initialize_database(database_path: Path) -> None:
    with connection(database_path) as db:
        db.executescript(SCHEMA)
        columns = {row['name'] for row in db.execute('PRAGMA table_info(assignments)')}
        if 'archived' not in columns:
            db.execute('ALTER TABLE assignments ADD COLUMN archived INTEGER NOT NULL DEFAULT 0 CHECK (archived IN (0, 1))')
        if 'due_at' not in columns:
            db.execute('ALTER TABLE assignments ADD COLUMN due_at TEXT DEFAULT NULL')
        submission_columns = {row['name'] for row in db.execute('PRAGMA table_info(submissions)')}
        if 'review_status' not in submission_columns:
            db.execute("ALTER TABLE submissions ADD COLUMN review_status TEXT NOT NULL DEFAULT 'pending'")
        if 'teacher_comment' not in submission_columns:
            db.execute("ALTER TABLE submissions ADD COLUMN teacher_comment TEXT NOT NULL DEFAULT ''")
        if 'user_id' not in submission_columns:
            db.execute('ALTER TABLE submissions ADD COLUMN user_id INTEGER REFERENCES users(id)')
        db.execute('CREATE INDEX IF NOT EXISTS idx_submissions_user ON submissions(user_id)')


def list_assignments(database_path: Path, query: str = "", subject: str = "", include_archived: bool = False,
                     limit: int | None = None, offset: int = 0, sort: str = "newest",
                     visible_ids: set[int] | None = None) -> list[dict]:
    with connection(database_path) as db:
        rows = db.execute(
            "SELECT id, title, subject, description, created_at, archived, due_at "
            "FROM assignments ORDER BY id DESC"
        ).fetchall()
        assignments = [dict(row) for row in rows]

    # For an early MVP, casefold in Python also handles Cyrillic case-insensitively.
    # Full-text indexing and pagination are planned when the dataset grows.
    normalized_query = query.strip().casefold()
    normalized_subject = subject.strip().casefold()
    filtered = [
        item for item in assignments
        if (visible_ids is None or item["id"] in visible_ids)
        and (include_archived or not item["archived"])
        and (not normalized_subject or item["subject"].casefold() == normalized_subject)
        and (
            not normalized_query
            or normalized_query in item["title"].casefold()
            or normalized_query in item["description"].casefold()
        )
    ]
    if sort == "oldest":
        filtered.sort(key=lambda item: item["id"])
    elif sort == "title":
        filtered.sort(key=lambda item: (item["title"].casefold(), item["id"]))
    elif sort != "newest":
        raise ValueError("Unsupported assignment sort order")
    return filtered[offset:offset + limit] if limit is not None else filtered[offset:]


def add_assignment(database_path: Path, title: str, subject: str, description: str, due_at: str | None = None) -> dict:
    with connection(database_path) as db:
        return insert_assignment(db, title, subject, description, due_at)


def insert_assignment(db: sqlite3.Connection, title: str, subject: str, description: str, due_at: str | None = None) -> dict:
    """Insert using the caller's transaction."""
    cursor = db.execute(
        "INSERT INTO assignments(title, subject, description, due_at) VALUES (?, ?, ?, ?)",
        (title, subject, description, due_at),
    )
    row = db.execute(
        "SELECT id, title, subject, description, created_at, archived, due_at FROM assignments WHERE id = ?",
        (cursor.lastrowid,),
    ).fetchone()
    return dict(row)


def assignment_exists(database_path: Path, assignment_id: int, include_archived: bool = True) -> bool:
    with connection(database_path) as db:
        return db.execute(
            "SELECT 1 FROM assignments WHERE id = ? AND (? OR archived = 0)",
            (assignment_id, int(include_archived)),
        ).fetchone() is not None


def set_assignment_archived(database_path: Path, assignment_id: int, archived: bool) -> dict | None:
    with connection(database_path) as db:
        cursor = db.execute(
            "UPDATE assignments SET archived = ? WHERE id = ?",
            (int(archived), assignment_id),
        )
        if cursor.rowcount == 0:
            return None
        row = db.execute(
            "SELECT id, title, subject, description, created_at, archived, due_at FROM assignments WHERE id = ?",
            (assignment_id,),
        ).fetchone()
        return dict(row)


def add_submission(database_path: Path, assignment_id: int, student_name: str, answer: str,
                   user_id: int | None = None) -> dict:
    with connection(database_path) as db:
        return insert_submission(db, assignment_id, student_name, answer, user_id)


def insert_submission(db: sqlite3.Connection, assignment_id: int, student_name: str, answer: str, user_id: int | None = None) -> dict:
    """Insert using the caller's transaction."""
    cursor = db.execute(
        "INSERT INTO submissions(assignment_id, student_name, answer, user_id) VALUES (?, ?, ?, ?)",
        (assignment_id, student_name, answer, user_id),
    )
    row = db.execute(
        "SELECT id, assignment_id, student_name, user_id, answer, submitted_at, review_status, teacher_comment "
        "FROM submissions WHERE id = ?",
        (cursor.lastrowid,),
    ).fetchone()
    return dict(row)


def list_submissions(database_path: Path, assignment_id: int) -> list[dict]:
    with connection(database_path) as db:
        rows = db.execute(
            "SELECT id, assignment_id, student_name, user_id, answer, submitted_at, "
            "review_status, teacher_comment FROM submissions WHERE assignment_id = ? ORDER BY id DESC",
            (assignment_id,),
        ).fetchall()
        return [dict(row) for row in rows]


def review_submission(database_path: Path, assignment_id: int, submission_id: int,
                      review_status: str, teacher_comment: str) -> dict | None:
    """Update one submission only when it belongs to the requested assignment."""
    with connection(database_path) as db:
        cursor = db.execute(
            "UPDATE submissions SET review_status = ?, teacher_comment = ? "
            "WHERE id = ? AND assignment_id = ?",
            (review_status, teacher_comment, submission_id, assignment_id),
        )
        if cursor.rowcount == 0:
            return None
        row = db.execute(
            "SELECT id, assignment_id, student_name, user_id, answer, submitted_at, "
            "review_status, teacher_comment FROM submissions WHERE id = ?",
            (submission_id,),
        ).fetchone()
        return dict(row)


def create_user(database_path: Path, username: str, password_hash: str, role: str) -> dict:
    """Persist a provisioned account; never return the stored password hash."""
    if role not in ("teacher", "student"):
        raise ValueError("Unsupported user role")
    if not isinstance(username, str):
        raise ValueError("Username must be a string")
    normalized_username = username.strip().casefold()
    if (
        not 3 <= len(normalized_username) <= 80
        or any(character.isspace() or ord(character) < 32 for character in normalized_username)
    ):
        raise ValueError("Username must contain 3 to 80 non-whitespace characters")
    if not isinstance(password_hash, str) or not password_hash.startswith("scrypt$"):
        raise ValueError("Expected a scrypt password hash")
    with connection(database_path) as db:
        cursor = db.execute(
            "INSERT INTO users(username, password_hash, role) VALUES (?, ?, ?)",
            (normalized_username, password_hash, role),
        )
        row = db.execute(
            "SELECT id, username, role, created_at FROM users WHERE id = ?",
            (cursor.lastrowid,),
        ).fetchone()
        return dict(row)


def get_user_credentials(database_path: Path, username: str) -> dict | None:
    """Internal lookup for future authentication; do not expose via public API."""
    with connection(database_path) as db:
        row = db.execute(
            "SELECT id, username, password_hash, role FROM users WHERE username = ?",
            (username.strip().casefold(),),
        ).fetchone()
        return dict(row) if row is not None else None


def store_session(database_path: Path, token_hash: str, user_id: int, expires_at: int) -> None:
    """Persist only a SHA-256 digest of the opaque session token."""
    with connection(database_path) as db:
        db.execute(
            "INSERT INTO sessions(token_hash, user_id, expires_at) VALUES (?, ?, ?)",
            (token_hash, user_id, expires_at),
        )


def store_authenticated_session(database_path: Path, token_hash: str, user_id: int,
                                expires_at: int, expected_password_hash: str) -> bool:
    """Do not issue a session if the verified password was concurrently replaced."""
    with connection(database_path) as db:
        return db.execute(
            "INSERT INTO sessions(token_hash, user_id, expires_at) "
            "SELECT ?, id, ? FROM users WHERE id = ? AND password_hash = ?",
            (token_hash, expires_at, user_id, expected_password_hash),
        ).rowcount == 1


def get_session_user(database_path: Path, token_hash: str, now: int) -> dict | None:
    """Return the active session owner without exposing password hashes."""
    with connection(database_path) as db:
        row = db.execute(
            "SELECT users.id, users.username, users.role FROM sessions "
            "JOIN users ON users.id = sessions.user_id "
            "WHERE sessions.token_hash = ? AND sessions.expires_at > ?",
            (token_hash, now),
        ).fetchone()
        return dict(row) if row is not None else None


def revoke_session(database_path: Path, token_hash: str) -> bool:
    """Idempotently revoke one session, without affecting other devices."""
    with connection(database_path) as db:
        return db.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash,)).rowcount > 0


def prune_expired_sessions(database_path: Path, now: int) -> int:
    """Remove expired sessions on demand; no destructive schema changes."""
    with connection(database_path) as db:
        return db.execute("DELETE FROM sessions WHERE expires_at <= ?", (now,)).rowcount


def list_user_submissions(database_path: Path, user_id: int) -> list[dict]:
    """Only rows explicitly owned by this account; legacy anonymous rows are excluded."""
    with connection(database_path) as db:
        rows = db.execute(
            "SELECT submissions.id, submissions.assignment_id, submissions.student_name, "
            "submissions.user_id, submissions.answer, submissions.submitted_at, "
            "submissions.review_status, submissions.teacher_comment, "
            "assignments.title AS assignment_title, assignments.subject AS assignment_subject, "
            "assignments.archived AS assignment_archived "
            "FROM submissions JOIN assignments ON assignments.id = submissions.assignment_id "
            "WHERE submissions.user_id = ? ORDER BY submissions.id DESC", (user_id,)
        ).fetchall()
        return [dict(row) for row in rows]
