"""Optional authenticated-only submission mode for local demonstrations."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from practicum.app import create_app


class AuthenticatedSubmissionModeTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.database = Path(self.folder.name) / "demo.db"

    def test_anonymous_submission_rejected_when_disabled(self):
        with TestClient(create_app(database_path=self.database, teacher_key="test-key",
                                   anonymous_submissions_enabled=False,
                                   session_cookie_secure=False)) as client:
            assignment = client.post("/api/assignments", headers={"X-Teacher-Key": "test-key"},
                                     json={"title": "Test assignment", "subject": "Math",
                                           "description": "A synthetic task for API tests."})
            self.assertEqual(assignment.status_code, 201)
            url = f"/api/assignments/{assignment.json()['id']}/submissions"
            payload = {"student_name": "Demo Student", "answer": "synthetic answer"}
            self.assertEqual(client.post(url, json=payload).status_code, 401)
            self.assertEqual(client.post("/api/auth/register", json={
                "username": "demo_student", "password": "synthetic-password-123",
            }).status_code, 201)
            self.assertEqual(client.post("/api/auth/login", json={
                "username": "demo_student", "password": "synthetic-password-123",
            }).status_code, 200)
            result = client.post(url, json=payload)
            self.assertEqual(result.status_code, 201)
            self.assertEqual(result.json()["student_name"], "demo_student")
            self.assertIsNotNone(result.json()["user_id"])
            self.assertEqual(client.post("/api/auth/logout").status_code, 204)
            self.assertEqual(client.post(url, json=payload).status_code, 401)

    def test_anonymous_mode_remains_available_by_default(self):
        with patch.dict(os.environ, {"ANONYMOUS_SUBMISSIONS_ENABLED": "true"}):
            with TestClient(create_app(database_path=self.database, teacher_key="test-key")) as client:
                assignment = client.post("/api/assignments", headers={"X-Teacher-Key": "test-key"},
                                         json={"title": "Test assignment", "subject": "Math",
                                               "description": "A synthetic task for API tests."})
                result = client.post(f"/api/assignments/{assignment.json()['id']}/submissions",
                                     json={"student_name": "Demo Student", "answer": "test"})
                self.assertEqual(result.status_code, 201)
                self.assertIsNone(result.json()["user_id"])

    def test_environment_disables_anonymous_submissions(self):
        with patch.dict(os.environ, {"ANONYMOUS_SUBMISSIONS_ENABLED": "false"}):
            with TestClient(create_app(database_path=self.database)) as client:
                self.assertFalse(client.get("/api/config").json()["anonymous_submissions_enabled"])

    def test_invalid_environment_rejected(self):
        with patch.dict(os.environ, {"ANONYMOUS_SUBMISSIONS_ENABLED": "sometimes"}):
            with self.assertRaisesRegex(ValueError, "ANONYMOUS_SUBMISSIONS_ENABLED"):
                create_app(database_path=self.database)


if __name__ == "__main__":
    unittest.main()
