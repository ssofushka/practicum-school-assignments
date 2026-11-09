"""Safe CSV serialization for teacher-only submission exports."""

import csv
import io


def safe_cell(value: object) -> str:
    """Prevent spreadsheet formula execution from untrusted text."""
    text = str(value)
    if text.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + text
    return text


def submissions_csv(rows: list[dict]) -> bytes:
    """Produce UTF-8 BOM CSV with consistent column order."""
    output = io.StringIO(newline="")
    writer = csv.writer(output, lineterminator="\r\n")
    writer.writerow(["ID", "Задание", "Ученик", "Ответ", "Дата отправки (UTC)"])
    for row in rows:
        writer.writerow([
            row["id"],
            row["assignment_id"],
            safe_cell(row["student_name"]),
            safe_cell(row["answer"]),
            row["submitted_at"],
        ])
    return output.getvalue().encode("utf-8-sig")
