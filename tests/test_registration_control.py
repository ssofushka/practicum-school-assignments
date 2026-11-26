"""Public registration controls for local demo deployments."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from practicum import db
from practicum.app import create_app
from practicum.passwords import hash_password


class RegistrationControlTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.database = Path(self.directory.name) / "registration.db"

    def test_disabled_registration_does_not_create_account(self):
        with TestClient(create_app(database_path=self.database, registration_enabled=False)) as client:
            config = client.get("/api/config")
            self.assertEqual(config.json(), {"student_registration_enabled": False,
                                             "anonymous_submissions_enabled": True,
                                             "legacy_teacher_key_enabled": True,
                                              "student_invitation_required": False})
            self.assertEqual(config.headers["cache-control"], "no-store")
            response = client.post("/api/auth/register", json={
                "username": "demo_student", "password": "synthetic-password-123",
            })
            self.assertEqual(response.status_code, 403)
            self.assertIsNone(db.get_user_credentials(self.database, "demo_student"))

    def test_existing_accounts_can_still_sign_in(self):
        with TestClient(create_app(database_path=self.database, registration_enabled=False,
                                   session_cookie_secure=False)) as client:
            db.create_user(self.database, "demo_student", hash_password("synthetic-password-123"), "student")
            response = client.post("/api/auth/login", json={
                "username": "demo_student", "password": "synthetic-password-123",
            })
            self.assertEqual(response.status_code, 200)
            self.assertEqual(client.get("/api/auth/me").status_code, 200)

    def test_registration_enabled_by_default_for_demo(self):
        with patch.dict(os.environ, {"STUDENT_REGISTRATION_ENABLED": "true"}):
            with TestClient(create_app(database_path=self.database)) as client:
                self.assertTrue(client.get("/api/config").json()["student_registration_enabled"])
                response = client.post("/api/auth/register", json={
                    "username": "demo_student", "password": "synthetic-password-123",
                })
                self.assertEqual(response.status_code, 201)

    def test_environment_flag_disables_registration(self):
        with patch.dict(os.environ, {"STUDENT_REGISTRATION_ENABLED": "false"}):
            with TestClient(create_app(database_path=self.database)) as client:
                self.assertFalse(client.get("/api/config").json()["student_registration_enabled"])

    def test_invitation_policy_is_public_without_exposing_credentials(self):
        with TestClient(create_app(database_path=self.database, teacher_key="synthetic-secret",
                                   invitation_required=True)) as client:
            config = client.get("/api/config")
            self.assertEqual(config.status_code, 200)
            self.assertTrue(config.json()["student_invitation_required"])
            self.assertNotIn("synthetic-secret", config.text)
            self.assertEqual(config.headers["cache-control"], "no-store")
            self.assertEqual(client.post("/api/auth/register", json={
                "username": "demo_student", "password": "synthetic-password-123",
            }).status_code, 403)

    def test_invitation_policy_environment_and_validation(self):
        for value, expected in (("true", True), ("false", False)):
            with self.subTest(value=value), patch.dict(os.environ, {"STUDENT_INVITATION_REQUIRED": value}):
                with TestClient(create_app(database_path=self.database)) as client:
                    self.assertIs(client.get("/api/config").json()["student_invitation_required"], expected)
        with patch.dict(os.environ, {"STUDENT_INVITATION_REQUIRED": "sometimes"}):
            with self.assertRaisesRegex(ValueError, "STUDENT_INVITATION_REQUIRED"):
                create_app(database_path=self.database)

    def test_invalid_environment_flag_fails_closed(self):
        with patch.dict(os.environ, {"STUDENT_REGISTRATION_ENABLED": "sometimes"}):
            with self.assertRaisesRegex(ValueError, "STUDENT_REGISTRATION_ENABLED"):
                create_app(database_path=self.database)


if __name__ == "__main__":
    unittest.main()
