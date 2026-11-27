"""Immutable assignment audiences; existing assignments remain public."""
from pathlib import Path

from practicum import db


SCHEMA = """
CREATE TABLE IF NOT EXISTS assignment_audiences (
    assignment_id INTEGER PRIMARY KEY REFERENCES assignments(id) ON DELETE CASCADE,
    teacher_id INTEGER NOT NULL REFERENCES users(id)
);
CREATE TABLE IF NOT EXISTS assignment_groups (
    assignment_id INTEGER NOT NULL REFERENCES assignment_audiences(assignment_id) ON DELETE CASCADE,
    group_id INTEGER NOT NULL REFERENCES study_groups(id),
    PRIMARY KEY (assignment_id, group_id)
);
CREATE INDEX IF NOT EXISTS idx_assignment_groups_group ON assignment_groups(group_id);
"""


def initialize(database: Path) -> None:
    with db.connection(database) as conn:
        conn.executescript(SCHEMA)


def create(database: Path, teacher_id: int, group_ids: list[int], title: str,
           subject: str, description: str, due_at: str | None) -> dict | None:
    """Validate ownership and persist the assignment and all links atomically."""
    ids = sorted(set(group_ids))
    if not ids or len(ids) > 50:
        raise ValueError("Expected 1 to 50 groups")
    with db.connection(database) as conn:
        conn.execute("BEGIN IMMEDIATE")
        owned = {row["id"] for row in conn.execute(
            "SELECT id FROM study_groups WHERE teacher_id = ?", (teacher_id,)
        )}
        if not set(ids).issubset(owned):
            return None
        assignment = db.insert_assignment(conn, title, subject, description, due_at)
        conn.execute("INSERT INTO assignment_audiences VALUES (?, ?)", (assignment["id"], teacher_id))
        conn.executemany("INSERT INTO assignment_groups VALUES (?, ?)",
                         [(assignment["id"], group_id) for group_id in ids])
        return {**assignment, "group_ids": ids}


def _identity(account: dict | None) -> tuple[int | None, int | None]:
    if account is None:
        return None, None
    return (account["id"], None) if account["role"] == "teacher" else (None, account["id"])


VISIBLE = """
SELECT a.id FROM assignments a
LEFT JOIN assignment_audiences audience ON audience.assignment_id = a.id
WHERE (audience.assignment_id IS NULL OR audience.teacher_id = ?
    OR EXISTS (
        SELECT 1 FROM assignment_groups ag
        JOIN group_members gm ON gm.group_id = ag.group_id
        WHERE ag.assignment_id = a.id AND gm.student_id = ?
    ))
"""


def visible_ids(database: Path, account: dict | None) -> set[int]:
    with db.connection(database) as conn:
        return {row["id"] for row in conn.execute(VISIBLE, _identity(account))}


def can_manage(database: Path, assignment_id: int, account: dict | None) -> bool:
    teacher_id, _ = _identity(account)
    with db.connection(database) as conn:
        return conn.execute(
            "SELECT 1 FROM assignments a LEFT JOIN assignment_audiences audience "
            "ON audience.assignment_id = a.id WHERE a.id = ? "
            "AND (audience.assignment_id IS NULL OR audience.teacher_id = ?)",
            (assignment_id, teacher_id),
        ).fetchone() is not None


def submit(database: Path, assignment_id: int, account: dict | None,
           student_name: str, answer: str) -> dict | None:
    """Check current membership and archive status in the same write transaction."""
    if account is not None and account["role"] != "student":
        return None
    with db.connection(database) as conn:
        conn.execute("BEGIN IMMEDIATE")
        allowed = conn.execute(
            VISIBLE + " AND a.id = ? AND a.archived = 0",
            (*_identity(account), assignment_id),
        ).fetchone()
        if allowed is None:
            return None
        return db.insert_submission(conn, assignment_id,
                                    account["username"] if account else student_name,
                                    answer, account["id"] if account else None)
