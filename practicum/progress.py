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
    if status == "missing":
        counts["overdue_missing"] += int(overdue)
    else:
        counts["missing"] -= 1
        counts[status] += 1


def summarize(snapshot: dict, now: datetime) -> dict:
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("Report time must include a timezone")
    members = snapshot["members"]
    assignments = snapshot["assignments"]
    latest = {(row["user_id"], row["assignment_id"]): row["review_status"]
              for row in snapshot["latest"]}
    overdue = {a["id"]: _past_due(a["due_at"], now) for a in assignments}
    students = [{**member, **_counts(len(assignments))} for member in members]
    tasks = [{**assignment, **_counts(len(members))} for assignment in assignments]
    total = _counts(len(members) * len(assignments))
    for student in students:
        for task in tasks:
            status = latest.get((student["id"], task["id"]), "missing")
            for counts in (student, task, total):
                _record(counts, status, overdue[task["id"]])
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
