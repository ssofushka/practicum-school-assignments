"""Read a consistent, owner-scoped snapshot for group progress reports."""
from pathlib import Path

from practicum.db import connection


def snapshot(database: Path, teacher_id: int, group_id: int) -> dict | None:
    """Read current members, active assigned tasks and latest owned submissions.

    Public assignments and anonymous submissions are deliberately excluded.
    The read transaction prevents mixing membership or review states from
    different moments when a teacher changes the group concurrently.
    """
    with connection(database) as conn:
        conn.execute("BEGIN")
        group = conn.execute(
            "SELECT id, name FROM study_groups WHERE id = ? AND teacher_id = ?",
            (group_id, teacher_id),
        ).fetchone()
        if group is None:
            return None
        members = conn.execute(
            "SELECT u.id, u.username FROM group_members gm "
            "JOIN users u ON u.id = gm.student_id "
            "WHERE gm.group_id = ? AND u.role = 'student' ORDER BY u.username, u.id",
            (group_id,),
        ).fetchall()
        assignments = conn.execute(
            "SELECT a.id, a.title, a.subject, a.due_at FROM assignments a "
            "JOIN assignment_groups ag ON ag.assignment_id = a.id "
            "JOIN assignment_audiences au ON au.assignment_id = a.id "
            "WHERE ag.group_id = ? AND au.teacher_id = ? AND a.archived = 0 ORDER BY a.id",
            (group_id, teacher_id),
        ).fetchall()
        latest = conn.execute(
            """
            SELECT s.assignment_id, s.user_id, s.review_status
            FROM submissions s
            JOIN (
                SELECT MAX(candidate.id) AS latest_id
                FROM submissions candidate
                JOIN group_members gm ON gm.student_id = candidate.user_id
                JOIN assignment_groups ag ON ag.assignment_id = candidate.assignment_id
                JOIN assignment_audiences au ON au.assignment_id = candidate.assignment_id
                JOIN assignments a ON a.id = candidate.assignment_id
                WHERE gm.group_id = ? AND ag.group_id = ?
                    AND au.teacher_id = ? AND a.archived = 0
                GROUP BY candidate.assignment_id, candidate.user_id
            ) latest ON latest.latest_id = s.id
            """,
            (group_id, group_id, teacher_id),
        ).fetchall()
        return {
            "group": dict(group),
            "members": [dict(row) for row in members],
            "assignments": [dict(row) for row in assignments],
            "latest": [dict(row) for row in latest],
        }
