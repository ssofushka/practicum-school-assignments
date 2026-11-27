"""Summarize the latest submission per current member and active assignment."""
from datetime import datetime, timezone
from pathlib import Path

from practicum import progress_data


def _counts(total: int) -> dict:
    return {"total": total, "accepted": 0, "pending": 0, "revision": 0,
            "missing": total, "overdue_missing": 0}


def _past_due(value: str | None, now: datetime) -> bool:
    if not value:
        return False
    try:
        due = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return due.tzinfo is not None and due < now
    except ValueError:
        return False


def _record(counts: dict, status: str, overdue: bool) -> None:
    counts["missing"] -= 1
    counts["overdue_missing"] -= int(overdue)
    counts[status] += 1


def summarize(snapshot: dict, now: datetime) -> dict:
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("Report time must include a timezone")
    members = snapshot["members"]
    assignments = snapshot["assignments"]
    overdue = {a["id"]: _past_due(a["due_at"], now) for a in assignments}
    past_due_count = sum(overdue.values())
    students = [{**member, **_counts(len(assignments)), "overdue_missing": past_due_count}
                for member in members]
    tasks = [{**assignment, **_counts(len(members)),
              "overdue_missing": len(members) if overdue[assignment["id"]] else 0}
             for assignment in assignments]
    total = _counts(len(members) * len(assignments))
    total["overdue_missing"] = len(members) * past_due_count
    student_by_id = {student["id"]: student for student in students}
    task_by_id = {task["id"]: task for task in tasks}
    # Start with all expected submissions missing; process only existing latest
    # attempts. This avoids materializing or scanning a student × task matrix.
    for row in snapshot["latest"]:
        student = student_by_id[row["user_id"]]
        task = task_by_id[row["assignment_id"]]
        for counts in (student, task, total):
            _record(counts, row["review_status"], overdue[task["id"]])
    return {
        "group": snapshot["group"],
        "generated_at": now.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
        "student_count": len(students),
        "assignment_count": len(tasks),
        "summary": total,
        "students": students,
        "assignments": tasks,
    }


def group_report(database: Path, teacher_id: int, group_id: int) -> dict | None:
    snapshot = progress_data.snapshot(database, teacher_id, group_id)
    return None if snapshot is None else summarize(snapshot, datetime.now(timezone.utc))
