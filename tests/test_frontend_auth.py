"""Regression checks for the browser authentication integration.

These tests use only the standard library and run in the existing CI job.
They complement the API session tests; they are not a browser E2E suite.
"""

import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class BrowserAuthIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
        cls.javascript = (ROOT / "frontend" / "app.js").read_text(encoding="utf-8")

    def test_forms_and_private_feedback_have_stable_targets(self):
        for element_id in (
            "account-toggle", "account-panel", "account-guest", "account-signed-in",
            "login-form", "login-name", "login-password", "register-form",
            "register-name", "register-password", "logout-button",
            "account-identity", "my-submissions",
        ):
            with self.subTest(element_id=element_id):
                self.assertIn(f'id="{element_id}"', self.html)

    def test_browser_uses_existing_auth_api_and_private_results(self):
        for route in (
            "/api/auth/me", "/api/auth/login", "/api/auth/register",
            "/api/auth/logout", "/api/me/submissions",
        ):
            with self.subTest(route=route):
                self.assertIn(route, self.javascript)

    def test_invitation_field_follows_public_registration_policy(self):
        self.assertIn("state.invitationRequired = Boolean(config.student_invitation_required)", self.javascript)
        self.assertIn('invitationLabel.htmlFor = "register-invitation"', self.javascript)
        self.assertIn('invitationInput.type = "password"', self.javascript)
        self.assertIn("invitationInput.required = required", self.javascript)
        self.assertIn("invitationInput.disabled = !required", self.javascript)
        self.assertIn("if (state.invitationRequired) payload.invitation = invitationInput.value.trim()", self.javascript)
        self.assertIn('invitationInput.value = "";', self.javascript)

    def test_logout_accepts_empty_204_response(self):
        self.assertIn("response.status === 204 ? null", self.javascript)
        self.assertIn('credentials: "same-origin"', self.javascript)

    def test_student_submission_does_not_use_an_arbitrary_display_name(self):
        self.assertIn('state.account?.role === "student" ? state.account.username', self.javascript)
        self.assertIn('find("student-name").disabled = signedIn', self.javascript)


if __name__ == "__main__":
    unittest.main()
