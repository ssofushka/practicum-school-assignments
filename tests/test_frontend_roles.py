"""Regression checks for role-aware browser submission controls."""

import unittest
from pathlib import Path


SCRIPT = (Path(__file__).resolve().parents[1] / "frontend" / "app.js").read_text(encoding="utf-8")


class RoleAwareFrontendTests(unittest.TestCase):
    def test_teacher_cannot_open_student_answer_form(self):
        self.assertIn('if (state.account?.role === "teacher") return;', SCRIPT)
        self.assertIn('state.account?.role !== "teacher") actions.append(reply)', SCRIPT)

    def test_active_teacher_assignment_not_labeled_archived(self):
        self.assertIn('if (assignment.archived) card.append(element("span", "subject-pill", "В архиве"))', SCRIPT)

    def test_student_login_closes_legacy_teacher_panel(self):
        self.assertIn('state.account?.role === "student" && state.teacherOpen', SCRIPT)
        self.assertIn('find("teacher-panel").classList.add("hidden")', SCRIPT)
        self.assertIn('find("archive-filter").checked = false', SCRIPT)

    def test_teacher_login_closes_previous_answer_panel(self):
        self.assertIn('state.selectedAssignment = null;', SCRIPT)
        self.assertIn('find("answer-panel").classList.add("hidden")', SCRIPT)


if __name__ == "__main__":
    unittest.main()
