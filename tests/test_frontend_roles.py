"""Regression checks for role-aware browser submission controls."""

import unittest
from pathlib import Path


SCRIPT = (Path(__file__).resolve().parents[1] / "frontend" / "app.js").read_text(encoding="utf-8")


class RoleAwareFrontendTests(unittest.TestCase):
    def test_teacher_cannot_open_student_answer_form(self):
        self.assertIn('if (state.account?.role === "teacher") return;', SCRIPT)
        self.assertRegex(SCRIPT, r'if \(!assignment\.archived && state\.account\?\.role !== "teacher"\) \{[^}]*actions\.append\(reply\);')

    def test_login_required_mode_offers_login_instead_of_answer_form(self):
        self.assertIn('!state.anonymousSubmissionsEnabled && !state.account', SCRIPT)
        self.assertIn('openAccountPanelForLogin();', SCRIPT)
        self.assertIn('Войти, чтобы выполнить →', SCRIPT)
        self.assertIn('find("login-name").focus()', SCRIPT)

    def test_public_configuration_drives_browser_submission_mode(self):
        self.assertIn('state.anonymousSubmissionsEnabled = Boolean(config.anonymous_submissions_enabled)', SCRIPT)
        self.assertIn('anonymousSubmissionsEnabled: true', SCRIPT)

    def test_guest_answer_form_is_closed_when_login_becomes_required(self):
        self.assertIn('!state.anonymousSubmissionsEnabled && !signedIn', SCRIPT)
        self.assertIn('find("answer-panel").classList.add("hidden")', SCRIPT)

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
