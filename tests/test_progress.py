"""Deterministic report arithmetic and deadline boundary tests."""
import unittest
from datetime import datetime, timezone

from practicum.progress import summarize


class ProgressTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 11, 27, 12, tzinfo=timezone.utc)
        self.snapshot = {
            "group": {"id": 1, "name": "Демо"},
            "members": [{"id": 1, "username": "demo_one"}, {"id": 2, "username": "demo_two"}],
            "assignments": [
                {"id": 10, "title": "Past", "subject": "IT", "due_at": "2026-11-27T11:59:59Z"},
                {"id": 11, "title": "Boundary", "subject": "IT", "due_at": "2026-11-27T15:00:00+03:00"},
                {"id": 12, "title": "No deadline", "subject": "IT", "due_at": None},
            ],
            "latest": [
                {"user_id": 1, "assignment_id": 10, "review_status": "accepted"},
                {"user_id": 1, "assignment_id": 11, "review_status": "pending"},
                {"user_id": 2, "assignment_id": 12, "review_status": "revision"},
            ],
        }

    def test_totals_and_deadline_boundary(self):
        report = summarize(self.snapshot, self.now)
        self.assertEqual(report["summary"], {
            "total": 6, "accepted": 1, "pending": 1, "revision": 1,
            "missing": 3, "overdue_missing": 1,
        })
        self.assertEqual(report["students"][0]["overdue_missing"], 0)
        self.assertEqual(report["students"][1]["overdue_missing"], 1)
        self.assertEqual(report["assignments"][1]["overdue_missing"], 0)
        self.assertEqual(report["generated_at"], "2026-11-27T12:00:00Z")
        for counts in [report["summary"], *report["students"], *report["assignments"]]:
            self.assertEqual(counts["total"], sum(counts[k] for k in ("accepted", "pending", "revision", "missing")))
            self.assertLessEqual(counts["overdue_missing"], counts["missing"])

    def test_empty_members_or_assignments(self):
        for field in ("members", "assignments"):
            snapshot = {**self.snapshot, field: [], "latest": []}
            report = summarize(snapshot, self.now)
            self.assertTrue(all(value == 0 for value in report["summary"].values()))

    def test_invalid_legacy_deadline_is_not_overdue(self):
        self.snapshot["assignments"][0]["due_at"] = "not-a-date"
        self.assertEqual(summarize(self.snapshot, self.now)["summary"]["overdue_missing"], 0)
        self.snapshot["assignments"][0]["due_at"] = "2026-11-01T12:00:00"
        self.assertEqual(summarize(self.snapshot, self.now)["summary"]["overdue_missing"], 0)

    def test_requires_aware_report_time(self):
        with self.assertRaises(ValueError):
            summarize(self.snapshot, self.now.replace(tzinfo=None))
