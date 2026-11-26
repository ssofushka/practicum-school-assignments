"""Teacher-owned groups and student membership, isolated from assignments."""
from pathlib import Path

from practicum.db import connection


SCHEMA = """
CREATE TABLE IF NOT EXISTS study_groups (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    teacher_id INTEGER NOT NULL REFERENCES users(id),
    name TEXT NOT NULL,
    name_key TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (teacher_id, name_key)
);
CREATE TABLE IF NOT EXISTS group_members (
    group_id INTEGER NOT NULL REFERENCES study_groups(id) ON DELETE CASCADE,
    student_id INTEGER NOT NULL REFERENCES users(id),
    PRIMARY KEY (group_id, student_id)
);
CREATE INDEX IF NOT EXISTS idx_group_members_student ON group_members(student_id);
"""


def initialize(database: Path) -> None:
    with connection(database) as conn:
        conn.executescript(SCHEMA)


def create_group(database: Path, teacher_id: int, name: str) -> dict:
    name = name.strip()
    if not 2 <= len(name) <= 80:
        raise ValueError("Group name must contain 2 to 80 characters")
    with connection(database) as conn:
        cursor = conn.execute(
            "INSERT INTO study_groups(teacher_id, name, name_key) VALUES (?, ?, ?)",
            (teacher_id, name, name.casefold()),
        )
        return dict(conn.execute(
            "SELECT id, name, created_at FROM study_groups WHERE id = ?", (cursor.lastrowid,)
        ).fetchone())


def teacher_groups(database: Path, teacher_id: int) -> list[dict]:
    with connection(database) as conn:
        return [dict(row) for row in conn.execute(
            "SELECT id, name, created_at FROM study_groups WHERE teacher_id = ? ORDER BY id", (teacher_id,)
        )]


def student_groups(database: Path, student_id: int) -> list[dict]:
    with connection(database) as conn:
        return [dict(row) for row in conn.execute(
            "SELECT g.id, g.name, g.created_at FROM study_groups g "
            "JOIN group_members m ON m.group_id = g.id WHERE m.student_id = ? ORDER BY g.id", (student_id,)
        )]


def _owned(conn, teacher_id: int, group_id: int) -> bool:
    return conn.execute("SELECT 1 FROM study_groups WHERE id = ? AND teacher_id = ?",
                        (group_id, teacher_id)).fetchone() is not None


def members(database: Path, teacher_id: int, group_id: int) -> list[dict] | None:
    with connection(database) as conn:
        if not _owned(conn, teacher_id, group_id):
            return None
        return [dict(row) for row in conn.execute(
            "SELECT u.id, u.username FROM group_members m JOIN users u ON u.id = m.student_id "
            "WHERE m.group_id = ? ORDER BY u.username, u.id", (group_id,)
        )]


def add_member(database: Path, teacher_id: int, group_id: int, username: str) -> dict | None:
    with connection(database) as conn:
        conn.execute("BEGIN IMMEDIATE")
        if not _owned(conn, teacher_id, group_id):
            return None
        student = conn.execute("SELECT id, username FROM users WHERE username = ? AND role = 'student'",
                               (username.strip().casefold(),)).fetchone()
        if student is None:
            return None
        conn.execute("INSERT INTO group_members(group_id, student_id) VALUES (?, ?) "
                     "ON CONFLICT(group_id, student_id) DO NOTHING", (group_id, student["id"]))
        return dict(student)


def remove_member(database: Path, teacher_id: int, group_id: int, student_id: int) -> bool:
    with connection(database) as conn:
        conn.execute("BEGIN IMMEDIATE")
        if not _owned(conn, teacher_id, group_id):
            return False
        conn.execute("DELETE FROM group_members WHERE group_id = ? AND student_id = ?", (group_id, student_id))
        return True
